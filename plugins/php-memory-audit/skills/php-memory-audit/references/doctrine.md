# Symfony / Doctrine memory patterns

Every pattern below is written as: what it looks like, why it explodes, the fix,
and how to tell a real hit from noise. The cost multiplier to keep in your head:
**a managed Doctrine entity costs roughly 3× the raw row size** once the identity
map and unit of work are counted. Hydrating a 40 MB table costs ~120 MB, and that
is before Twig renders anything.

## 1. Full hydration where scalars would do

```php
// the query
return $this->createQueryBuilder('e')->select('e')->getQuery()->getResult();
// the caller
foreach ($events as $e) { $xml .= $e->getId() . $e->getTitle(); }
```

Three fields used, every column of every row built into an object. This is the
single most common finding, and the sitemap or feed route is where it hurts most,
because crawlers hit those in parallel and can take every worker at once.

**Fix, in order of preference:**

```php
// 1. arrays: Doctrine never builds an object at all
->select('e.id, e.title, e.createdAt')->getQuery()->getArrayResult();

// 2. partial entities, when you need real objects downstream
->select('PARTIAL e.{id, title}')

// 3. a cursor, when the set is large but you process one at a time
foreach ($query->toIterable() as $row) { ... }
```

Swapping `getResult()` for `getArrayResult()` means the caller changes from
`$e->getTitle()` to `$e['title']`. That is the whole migration cost.

**Not a finding when:** the table is bounded and small (countries, roles, config),
or the code genuinely uses most of the entity and persists changes to it.

## 2. An identity map that is never cleared

```php
$users = $this->getUsers();          // all of them, hydrated
foreach ($to as $value) {
    $this->send(...);
    $this->updateSentStatus($value['user']);  // flush() every iteration
}                                    // clear() never called
```

`flush()` writes. It does not release. Every entity Doctrine touched stays in the
identity map for the life of the process, so memory grows in a straight line with
the length of the list and the command dies partway through a run.

```php
foreach ($subscribers as $subscriber) {
    // ... work, updateSentStatus() flushes
    $this->entityManager->clear();   // AFTER the flush, or you drop pending writes
}
```

Order matters: `clear()` before the flush throws away writes that were never
persisted. Where clearing everything is too blunt (you still need a reference
entity), `detach($entity)` on the one object does the job. Better still, avoid
filling the map at all by loading the driving list with `toIterable()`.

**Not a finding when:** the loop runs over a bounded set (a page of 50), or the
body already calls `clear()`, `detach()`, or streams.

## 3. N+1 lazy loads

```php
$events = $repo->getOnlyFutureEvents(20);   // PARTIAL, fine
foreach ($events as $event) {
    $participants = $event->getEventHasParticipants();  // one query each
```

N+1 is filed under "slow", but it is also a memory bug: every entity the lazy
load pulls in is pinned in the identity map for the rest of the request. On a
homepage that is 21 queries and a few hundred hydrated objects on every visit.

**Fix:** one query for all the ids, returning arrays.

```php
public function getAuthorsForArticleIds(array $ids): array
{
    return $this->createQueryBuilder('aa')
        ->select('IDENTITY(aa.article) AS article_id, a.id, a.name')
        ->join('aa.author', 'a')
        ->where('aa.article IN (:ids)')->setParameter('ids', $ids)
        ->getQuery()->getArrayResult();
}
```

`IDENTITY(x)` gives the foreign key without joining the whole related entity,
which matters when the association points at a parent class in an inheritance
map. Then index by `article_id` in PHP.

## 4. LIKE fed from user input

```php
$sql .= "WHERE s.title LIKE :letter";
$query->setParameter('letter', $letter . '%');   // $letter comes from ?letter=
```

`setParameter` protects against SQL injection and does **nothing** about wildcard
metacharacters. `?letter=%25` arrives as `%`, the bound value becomes `'%%'`, and
that matches every row in the table. Full hydration finishes the job. One
unauthenticated GET, no botnet, production down.

```php
$letter = addcslashes(mb_substr($letter, 0, 1), '\\%_');
$query->setParameter('letter', $letter . '%');
```

`mb_substr` clamps to one character (multibyte safe, and it also kills
`?letter=______________`), `addcslashes` escapes `%`, `_` and `\`.

Two things to put in the report when you find one of these: it is a **denial of
service primitive, not a performance bug**, and the same code almost always
exists in a sibling repository (the speakers index next to the companies index).
Grep for the shape before you close it.

## 5. Work repeated on every single request

```php
public function getGlobals(): array
{
    return [
        'filter_categories' => $this->categoryRepository->getCategoriesSelect($this->request),
        'filter_tags'       => $this->tagRepository->getTagsSelect($this->request),
    ];
}
```

`getGlobals()` runs on every render. Two uncached queries here are two queries
multiplied by all your traffic, and one of them is usually a raw GROUP BY.

**Fix:** split the request-independent data from the request-varying part, cache
the first with a short TTL, stamp the second in memory.

```php
$categories = $this->cache->get('filters.categories', function (ItemInterface $i) {
    $i->expiresAfter(300);
    return $this->categoryRepository->getCategoriesRaw();   // no request dependency
});
```

Same applies to `onKernelRequest`/`onKernelController` subscribers that query.

## 6. flush() inside a Doctrine post-event

```php
public function postUpdate(object $entity): void
{
    $log = new Log(...);
    $em->persist($log);
    $em->flush($log);        // inside an already-running flush cycle
}
```

This re-enters the flush cycle and can cascade back into the same listener. Under
load it spirals. `flush($entity)` with an argument is also gone in ORM 3, so the
code is on borrowed time regardless.

**Fix:** buffer during the request, write once after the response is sent.

```php
public function logActivity(...): void { $this->pending[] = $log; }

public function onKernelTerminate(): void
{
    foreach ($this->pending as $log) { $this->em->persist($log); }
    $this->em->flush();
}
```

Or dispatch a Messenger message and handle it async.

## 7. Whole files buffered into strings

`file_get_contents()` into a variable holds the entire file in memory, and then
whatever you pass it to holds a second copy. Stream with `fopen()` and a
write-stream API instead. This is the pattern that kills queue workers rather
than web requests, because the files there are user-uploaded and unbounded.

## 8. No instrumentation

If nothing logs peak memory, nobody can tell which route is guilty. This is worth
recommending before any code fix, because it converts guesswork into a list.

```php
public function onKernelTerminate(TerminateEvent $e): void
{
    $peak = memory_get_peak_usage(true);
    if ($peak > 0.75 * $this->limitBytes) {
        $this->logger->warning('HIGH MEMORY USAGE', [
            'route' => $e->getRequest()->attributes->get('_route'),
            'peak_mb' => round($peak / 1048576, 1),
        ]);
    }
}
```

For commands, log peak per N iterations. A flat line means the loop is clean; a
ramp means something is accumulating and you now know exactly where.

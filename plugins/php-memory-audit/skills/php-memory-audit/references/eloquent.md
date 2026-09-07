# Laravel / Eloquent memory patterns

Eloquent hides the cost better than Doctrine does, which makes these easier to
write and harder to spot. An Eloquent model is not free either: each one carries
its attributes, its original attribute copy for dirty tracking, its relations,
and a reference to the connection. A Collection of 100,000 models is not a list
of rows, it is 100,000 objects.

## 1. Whole-table loads

```php
$books = Book::all();                       // every row, every column, as models
$users = User::where('active', 1)->get();   // unbounded, just less obvious
```

**Fix, by situation:**

```php
// processing everything, one bounded batch at a time
Book::chunkById(500, function ($books) { ... });

// one row at a time, lowest memory, single query
foreach (Book::lazy() as $book) { ... }      // or ->cursor()

// showing a page to a human
$books = Book::paginate(50);

// you only need a few columns
Book::select('id', 'title')->get();
// or skip models entirely
DB::table('books')->select('id', 'title')->get();
```

`chunk()` vs `chunkById()`: `chunk()` uses OFFSET and will skip records if the
loop modifies the rows it is iterating. `chunkById()` walks the primary key and
is safe under mutation. Prefer it in anything that writes.

`cursor()` holds one model at a time but keeps the whole result set on the
database connection; `lazy()` chunks under the hood and is usually the better
default for very large sets.

**Not a finding when:** the table is bounded (countries, roles, plan tiers) or
the query already has a `limit`/`paginate`.

## 2. N+1 lazy loads

```php
$books = Book::latest()->take(20)->get();
foreach ($books as $book) {
    echo $book->author->name;      // one query per book, every related model retained
}
```

**Fix:** eager load, and only the columns you need.

```php
$books = Book::with('author:id,name')->latest()->take(20)->get();
```

Two ways to make this structural rather than a game of whack-a-mole:

```php
// app/Providers/AppServiceProvider.php
Model::preventLazyLoading(! app()->isProduction());
```

That turns every accidental lazy load into an exception in dev and staging, which
is how you stop shipping new ones. For an existing codebase, `Model::preventLazyLoading()`
plus a log handler in production tells you where they are without breaking anything.

## 3. LIKE fed from user input

```php
$q = $request->input('q');
Book::where('title', 'like', "%{$q}%")->get();
```

Bindings stop SQL injection and do not touch `%` and `_`. A user who sends `%`
gets a query that matches every row, and `get()` turns all of them into models.
When the result size is influenced by an anonymous caller, this is a denial of
service primitive, not a slow query.

```php
$q = str_replace(['\\', '%', '_'], ['\\\\', '\%', '\_'], mb_substr($q, 0, 64));
Book::where('title', 'like', "%{$q}%")->limit(100)->get();
```

Escape, clamp the length, and put a hard `limit()` on it. The limit is the part
that makes it a security control rather than an optimization.

## 4. Files buffered into strings

```php
Storage::disk('s3')->put($path, file_get_contents($localPath));
```

This holds the whole file in memory twice: once in the string, once in whatever
the driver builds from it. On a 400 MB upload inside a queue worker with a 512 MB
limit, it is fatal.

```php
$stream = fopen($localPath, 'rb');
Storage::disk('s3')->writeStream($path, $stream);
if (is_resource($stream)) { fclose($stream); }
```

Same rule for reading (`readStream`), for responses (`streamDownload`), and for
CSV export (write to a stream, never build the string).

## 5. Queue workers without bounds or a way back up

Two separate failures, and both need fixing:

```bash
php artisan queue:work --memory=256 --max-jobs=1000 --max-time=3600
```

`--memory` makes the worker exit cleanly before PHP kills it mid-job. `--max-jobs`
and `--max-time` recycle the process so slow accumulation never matters.

```yaml
worker:
  command: php artisan queue:work --memory=256 --max-jobs=1000
  restart: unless-stopped
```

Without `restart: unless-stopped`, one OOM means the queue is dead until a human
notices. A crash is a bug. A crash that stays down for three hours is an incident,
and it is a different bug with a different fix. Report both.

Also check `failed_jobs` handling: a job that OOMs mid-run and retries three times
just OOMs three times.

## 6. Work repeated on every request

View composers, global middleware, and `boot()` methods run everywhere. An
uncached query in any of them is multiplied by all traffic.

```php
$categories = Cache::remember('nav.categories', 300, fn () => Category::select('id','name')->get());
```

Cache the request-independent part, apply the request-varying part (the "active"
flag, the current filter) in memory afterwards.

## 7. No instrumentation

```php
// app/Http/Middleware/LogPeakMemory.php
public function handle($request, Closure $next)
{
    $response = $next($request);
    $peak = memory_get_peak_usage(true);
    if ($peak > 200 * 1024 * 1024) {
        Log::warning('HIGH MEMORY USAGE', [
            'route' => optional($request->route())->getName() ?? $request->path(),
            'peak_mb' => round($peak / 1048576, 1),
        ]);
    }
    return $response;
}
```

For jobs, log peak in the `after` hook or at the end of `handle()`. Without this,
every conversation about memory is guesswork.

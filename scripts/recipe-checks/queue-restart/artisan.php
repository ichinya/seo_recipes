<?php
// Only run the copies made by run.py in its private A and B directories.
declare(strict_types=1);

use Illuminate\Contracts\Console\Kernel;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Application;
use Illuminate\Foundation\Bootstrap\RegisterProviders;
use Illuminate\Queue\Events\WorkerStopping;
use Illuminate\Queue\Worker;
use Symfony\Component\Console\Input\ArgvInput;

if (PHP_SAPI !== 'cli' || basename(__FILE__) !== 'artisan' || !getenv('FIXTURE_AUTOLOAD')) {
    exit(2);
}
require getenv('FIXTURE_AUTOLOAD');
define('LAB', dirname(__DIR__));

function recordEvent(string $event): void
{
    $row = [$event, basename(__DIR__), getmypid(), PHP_VERSION, Application::VERSION, Worker::$restartable];
    file_put_contents(LAB.'/events', json_encode($row, JSON_THROW_ON_ERROR)."\n", FILE_APPEND | LOCK_EX);
}

final class Probe implements ShouldQueue
{
    public function __construct(public int $revision) {}

    public function handle(): void
    {
        recordEvent("start:$this->revision");
        if ($this->revision === 41) {
            touch(LAB.'/running');
            $deadline = hrtime(true) + 20_000_000_000;
            while (!is_file(LAB.'/finish')) {
                if (hrtime(true) >= $deadline) {
                    throw new RuntimeException('Restart barrier timed out');
                }
                usleep(50_000);
            }
        }
        recordEvent("done:$this->revision");
    }
}

$app = Application::configure(__DIR__)->withExceptions()->create();
$app->beforeBootstrapping(RegisterProviders::class, function ($app) {
    $app['config']->set([
        'database.default' => 'sqlite',
        'database.connections.sqlite' => ['driver' => 'sqlite', 'database' => LAB.'/jobs.sqlite'],
        'queue.default' => 'database',
        'queue.connections.database' => [
            'driver' => 'database', 'connection' => 'sqlite', 'table' => 'jobs',
            'queue' => 'sitemap', 'retry_after' => 90,
        ],
        'queue.failed.driver' => 'null',
        'cache.default' => 'file',
        'cache.stores.file' => ['driver' => 'file', 'path' => LAB.'/cache'],
    ]);
});
$app->make(Kernel::class)->bootstrap();
$app['events']->listen(WorkerStopping::class, fn ($event) => recordEvent('stop:'.$event->reason->name));

if (($argv[1] ?? '') === 'fixture:seed') {
    $app['db']->statement('CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, queue TEXT,
        payload TEXT, attempts INTEGER, reserved_at INTEGER, available_at INTEGER, created_at INTEGER)');
    foreach ([41, 42] as $revision) {
        $app['queue']->push(new Probe($revision));
    }
    exit(0);
}
exit($app->handleCommand(new ArgvInput()));

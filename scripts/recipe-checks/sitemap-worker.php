<?php
// One synthetic site. No framework, network, real clock or public files.
declare(strict_types=1);

function check(bool $ok, string $message): void
{
    if (!$ok) {
        throw new RuntimeException($message);
    }
}

final class Channel
{
    public array $receipts = [];
    public int $calls = 0;
    public bool $readable = true;

    public function send(string $key, string $message, bool $loseAck): bool
    {
        ++$this->calls;
        $this->receipts[$key] ??= $message;
        check($this->receipts[$key] === $message, 'Conflicting notification');
        return !$loseAck;
    }
}

final class Site
{
    public int $now = 100;
    public array $catalog = [41 => ['/', '/old'], 42 => ['/', '/new']];
    public array $files = [];
    public Channel $channel;
    private PDO $db;

    public function __construct()
    {
        $this->channel = new Channel();
        $this->db = new PDO('sqlite::memory:');
        $this->db->exec("CREATE TABLE head (generation INTEGER, wanted INTEGER, expires INTEGER,
            attempts INTEGER, phase TEXT, live TEXT);
            INSERT INTO head VALUES (0, 0, 0, 0, 'idle', NULL);
            CREATE TABLE outbox (id TEXT PRIMARY KEY, message TEXT, state TEXT)");
    }

    private function sql(string $sql, array $params = []): PDOStatement
    {
        $statement = $this->db->prepare($sql);
        $statement->execute($params);
        return $statement;
    }

    public function plan(array $job, int $reader): ?array
    {
        $rev = match ($job['schema'] ?? null) {
            1 => $job['revision'] ?? null,
            2 => $reader === 2 ? ($job['snapshot'] ?? null) : null,
            default => null,
        };
        if (!is_int($rev) || !isset($this->catalog[$rev]) || !in_array($reader, [1, 2], true)) {
            return null;
        }
        $urls = array_map(fn ($path) => 'https://shop.test'.$path, $this->catalog[$rev]);
        return [$rev, $urls, "Sitemap $rev ready"];
    }

    // The test scheduler issues a newer generation for every accepted attempt.
    public function prepare(array $job, int $reader): ?array
    {
        $plan = $this->plan($job, $reader);
        if ($plan === null) {
            return null;
        }
        [$rev, $urls, $message] = $plan;
        $claim = $this->sql("UPDATE head SET generation = generation + 1,
            attempts = CASE WHEN wanted = ? THEN attempts + 1 ELSE 1 END,
            wanted = ?, expires = ?, phase = 'working'
            WHERE wanted < ? OR (wanted = ? AND attempts < 2 AND phase != 'done'
                AND (phase = 'retry' OR expires <= ?)) RETURNING generation",
            [$rev, $rev, $this->now + 10, $rev, $rev, $this->now]);
        $generation = $claim->fetchColumn();
        if ($generation === false) {
            return null;
        }
        $path = "sitemap-$rev-$generation.xml";
        $xml = new SimpleXMLElement('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"/>');
        foreach ($urls as $url) {
            $xml->addChild('url')->addChild('loc', htmlspecialchars($url, ENT_XML1));
        }
        $this->files[$path] = ['revision' => $rev, 'xml' => $xml->asXML(), 'message' => $message];
        return [$generation, $rev];
    }

    private const OWNER = "generation = ? AND wanted = ? AND expires > ? AND phase = 'working'";

    public function fail(array $token): bool
    {
        return $this->sql("UPDATE head SET phase = 'retry' WHERE ".self::OWNER,
            [...$token, $this->now])->rowCount() === 1;
    }

    public function publish(array $token): bool
    {
        [$generation, $rev] = $token;
        $path = "sitemap-$rev-$generation.xml";
        $this->db->beginTransaction();
        try {
            $update = $this->sql("UPDATE head SET live = ?, phase = 'done' WHERE ".self::OWNER,
                [$path, $generation, $rev, $this->now]);
            if ($update->rowCount() !== 1) {
                $this->db->rollBack();
                return false;
            }
            check(isset($this->files[$path]), 'Missing attempt file');
            $this->sql("INSERT INTO outbox VALUES (?, ?, 'pending')",
                ["shop:$rev", $this->files[$path]['message']]);
            $this->db->commit();
            return true;
        } catch (Throwable $e) {
            $this->db->rollBack();
            throw $e;
        }
    }

    public function notify(int $rev, bool $loseAck = false): string
    {
        $key = "shop:$rev";
        $row = $this->sql('SELECT * FROM outbox WHERE id = ?', [$key])->fetch(PDO::FETCH_ASSOC);
        if (!$row || $row['state'] === 'sent') {
            return $row['state'] ?? 'absent';
        }
        $claim = $this->sql("UPDATE outbox SET state = 'unknown' WHERE id = ? AND state = 'pending'", [$key]);
        if ($claim->rowCount() === 1) {
            $confirmed = $this->channel->send($key, $row['message'], $loseAck);
        } else {
            $confirmed = $this->channel->readable && ($this->channel->receipts[$key] ?? null) === $row['message'];
        }
        if (!$confirmed) {
            return 'unknown';
        }
        $this->sql("UPDATE outbox SET state = 'sent' WHERE id = ?", [$key]);
        return 'sent';
    }

    public function writes(): int
    {
        return $this->db->query('SELECT total_changes()')->fetchColumn();
    }

    public function sqliteVersion(): string
    {
        return $this->db->getAttribute(PDO::ATTR_SERVER_VERSION);
    }

    public function verify(int $revision, array $expectedUrls, array $expectedReceipts): void
    {
        $path = $this->db->query('SELECT live FROM head')->fetchColumn();
        $current = $this->files[$path];
        check($current['revision'] === $revision, 'Wrong published revision');
        $xml = new SimpleXMLElement($current['xml']);
        $xml->registerXPathNamespace('s', 'http://www.sitemaps.org/schemas/sitemap/0.9');
        $urls = array_map('strval', $xml->xpath('/s:urlset/s:url/s:loc'));
        check($urls === $expectedUrls, 'Unexpected URLs in published XML');
        check($this->channel->receipts === $expectedReceipts, 'Unexpected notifications');
        check($this->channel->calls === count($expectedReceipts), 'Duplicate send');
        $sent = $this->db->query("SELECT id, state FROM outbox ORDER BY id")->fetchAll(PDO::FETCH_KEY_PAIR);
        check($sent === array_fill_keys(array_keys($expectedReceipts), 'sent'), 'Outbox mismatch');
    }
}

// Literal expectations are independent of the catalog, XML writer and planner.
$old = ['schema' => 1, 'revision' => 41];
$next = ['schema' => 2, 'snapshot' => 42];
$urls41 = ['https://shop.test/', 'https://shop.test/old'];
$urls42 = ['https://shop.test/', 'https://shop.test/new'];
$sent41 = ['shop:41' => 'Sitemap 41 ready'];
$sent42 = ['shop:42' => 'Sitemap 42 ready'];

$site = new Site();
foreach ([1, 2] as $reader) {
    check($site->plan($old, $reader) === [41, $urls41, 'Sitemap 41 ready'], 'Old plan changed');
}
$before = $site->writes();
foreach ([['schema' => 3], ['schema' => 1, 'revision' => 99], ['schema' => 2, 'snapshot' => '42']] as $bad) {
    check($site->prepare($bad, 2) === null, 'Incompatible history accepted');
}
check($before === $site->writes() && !$site->files && !$site->channel->calls, 'Side effect before validation');
$job = $site->prepare($old, 2);
check($site->publish($job) && !$site->publish($job), 'Queue redelivery published twice');
check($site->notify(41, true) === 'unknown', 'Lost ACK');
$site->channel->readable = false;
check($site->notify(41) === 'unknown', 'Unconfirmed delivery must stay unknown');
$site->channel->readable = true;
check($site->notify(41) === 'sent' && $site->notify(41) === 'sent', 'Receipt reconciliation');
$site->verify(41, $urls41, $sent41);

$site = new Site();
$a = $site->prepare($old, 1);
$site->now += 10;
check(!$site->publish($a), 'Expired lease accepted');
$b = $site->prepare($next, 2);
check(!$site->publish([$b[0], 41]) && !$site->publish($a), 'Stale revision accepted');
check($site->publish($b) && $site->notify(42) === 'sent', 'New owner failed');
$before = $site->writes();
check(!$site->fail($a) && !$site->publish($a), 'Late failure or result accepted');
check($site->prepare($old, 1) === null && $site->notify(41) === 'absent', 'Late timer or ACK');
check(count($site->files) === 2 && $site->writes() === $before, 'Stale writer modified state');
$site->verify(42, $urls42, $sent42);

$site = new Site();
$a = $site->prepare($old, 1);
check($site->fail($a), 'Expected first failure');
$b = $site->prepare($old, 2);
check(!$site->publish($a) && $site->fail($b), 'Stale attempt or second failure');
$site->now += 20;
$before = $site->writes();
check($site->prepare($old, 2) === null && !$site->publish($b), 'Retry limit exceeded');
check($site->writes() === $before && count($site->files) === 2 && !$site->channel->calls, 'Retry side effect');

$site = new Site();
check($site->publish($site->prepare($old, 1)) && $site->notify(41) === 'sent', 'Baseline');
$b = $site->prepare($next, 2);
$before = $site->writes();
check($site->plan($next, 1) === null, 'Old reader accepted the new history');
check($site->prepare($next, 1) === null && $site->writes() === $before, 'Unsafe rollback');
$site->verify(41, $urls41, $sent41);
// Force a failure between the conditional pointer update and the outbox insert.
unset($site->files["sitemap-42-{$b[0]}.xml"]);
try {
    $site->publish($b);
    throw new RuntimeException('Published a missing file');
} catch (RuntimeException $error) {
    check($error->getMessage() === 'Missing attempt file', 'Unexpected publication failure');
}
$site->verify(41, $urls41, $sent41);
check($site->fail($b), 'Transaction failed to restore the previous state');
check($site->publish($site->prepare($next, 2)) && $site->notify(42) === 'sent', 'Compatible recovery');
$site->verify(42, $urls42, $sent41 + $sent42);

echo json_encode(['php' => PHP_VERSION, 'sqlite' => $site->sqliteVersion(),
    'status' => 'PASS', 'queue' => 'NOTRUN', 'plugins' => 'NOTRUN'],
    JSON_THROW_ON_ERROR), PHP_EOL;

<?php
// Supply a disposable Composer project with the five Illuminate components in README.md.
declare(strict_types=1);

use Composer\InstalledVersions;
use Illuminate\Database\Capsule\Manager;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Translation\ArrayLoader;
use Illuminate\Translation\Translator;
use Illuminate\Validation\Factory;

require $argv[1].'/vendor/autoload.php';

class DemoOrder extends Model {
    public function lines() { return $this->hasMany(DemoLine::class, 'order_id'); }
    public function labels() { return $this->belongsToMany(DemoLabel::class, 'links', 'order_id', 'label_id'); }
}
class DemoLine extends Model {}
class DemoLabel extends Model {}

$db = new Manager();
$db->addConnection(['driver'=>'sqlite', 'database'=>':memory:']);
$db->bootEloquent();
$conn = $db->getConnection();
$conn->statement('CREATE TABLE demo_orders (id INTEGER PRIMARY KEY, tenant INTEGER)');
$conn->statement('CREATE TABLE demo_lines (id INTEGER PRIMARY KEY, order_id INTEGER, code TEXT)');
$conn->statement('CREATE TABLE demo_labels (id INTEGER PRIMARY KEY)');
$conn->statement('CREATE TABLE links (order_id INTEGER, label_id INTEGER, code TEXT)');
$values = ['blue', '>=', '<>', '', null];
foreach ([1, 2] as $tenant) {
    foreach ($values as $i => $code) {
        $id = $tenant * 10 + $i;
        $conn->table('demo_orders')->insert(compact('id', 'tenant'));
        $conn->table('demo_lines')->insert(['order_id'=>$id, 'code'=>$code]);
        $conn->table('demo_labels')->insert(['id'=>$id]);
        $conn->table('links')->insert(['order_id'=>$id, 'label_id'=>$id, 'code'=>$code]);
    }
}
$version = InstalledVersions::getPrettyVersion('illuminate/database');
$result = ['database'=>$version, 'php'=>PHP_VERSION, 'sqlite'=>SQLite3::version()['versionString'],
           'composer_lock'=>hash_file('sha256', $argv[1].'/composer.lock')];
$failed = [];
foreach ($values as $i => $value) {
    // All comparisons use an explicit operator. Null has its own business meaning.
    $q = DemoOrder::where('tenant', '=', 1);
    $ids = $q->whereRelation('lines', 'code', '=', $value)->orderBy('id')->pluck('id')->all();
    $labels = DemoOrder::findOrFail(10+$i)->labels()->wherePivot('code', '=', $value)
        ->pluck('demo_labels.id')->all();
    $others = DemoLine::whereBetween('order_id', [10, 14])->whereNot('code', '=', $value)
        ->orderBy('order_id')->pluck('order_id')->all();
    $expected = array_values(array_diff([10, 11, 12, 13], [10+$i]));
    $result['rows'][] = compact('value', 'ids', 'labels', 'others');
    if ($ids !== [10+$i] || $labels !== [10+$i] || $others !== $expected) $failed[] = "rows-$i";
}
$validator = new Factory(new Translator(new ArrayLoader(), 'en'));
$input = ['group'=>[['a.b'=>'omit', 'x*y'=>'omit', 'visible'=>'keep']]];
$rules = ['group.*.a\.b'=>'exclude', 'group.*.x\*y'=>'exclude', 'group.*.visible'=>'string'];
$result['validated'] = $validator->make($input, $rules)->validated();
if ($result['validated'] !== ['group'=>[['visible'=>'keep']]]) $failed[] = 'validated';
foreach ([['b','a','b'], ['1',1,'1',true,1]] as $i=>$sample) {
    $unique = collect($sample)->uniqueStrict()->values()->all();
    $result['unique'][] = $unique;
    if ($unique !== [['b','a'], ['1',1,true]][$i]) $failed[] = "unique-$i";
}
$result['failures'] = $failed;
echo json_encode($result, JSON_PRETTY_PRINT|JSON_THROW_ON_ERROR), PHP_EOL;
exit($failed ? 1 : 0);

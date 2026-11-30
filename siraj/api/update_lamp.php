<?php
// Siraj ESP32 form receiver. Normal requests keep the original CSV and MySQL routes.
header('Content-Type: application/json; charset=utf-8');
date_default_timezone_set('Asia/Riyadh');

function finish(array $result, int $code = 200): void {
    http_response_code($code);
    echo json_encode($result, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}

function appendSirajRow(string $file, array $header, array $row, &$reference = null): bool {
    $fp = @fopen($file, 'a+b');
    if (!$fp) return false;
    try {
        $deadline = microtime(true) + 0.6;
        while (!flock($fp, LOCK_EX | LOCK_NB, $busy)) {
            if (!$busy || microtime(true) >= $deadline) return false;
            usleep(10000);
        }
        $stat = fstat($fp);
        if ($stat === false) return false;
        if ($stat['size'] === 0) {
            if (fwrite($fp, "\xEF\xBB\xBF") !== 3 ||
                fputcsv($fp, $header, ',', '"', '') === false) return false;
        }
        if (fseek($fp, 0, SEEK_END) !== 0) return false;
        $offset = ftell($fp);
        if ($offset === false) return false;
        $ok = fputcsv($fp, $row, ',', '"', '') !== false && fflush($fp);
        if (!$ok || fseek($fp, $offset) !== 0) return false;
        $line = fgets($fp);
        if ($line === false) return false;
        $reference = ['offset'=>$offset,'sha256'=>hash('sha256',$line)];
        return true;
    } finally {
        fclose($fp);
    }
}

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    header('Allow: POST');
    finish(['status'=>'error','msg'=>'Send a form POST'],405);
}
$lamp_id = filter_var($_POST['lamp_id'] ?? null, FILTER_VALIDATE_INT, ['options'=>['min_range'=>1]]);
if (!$lamp_id) finish(['status'=>'error','msg'=>'no lamp_id'],400);

if (isset($_GET['check_model'])) finish(['status'=>'error','msg'=>'Use live CSV integration'],400);
if (!isset($_POST['seq']) || !ctype_digit((string)$_POST['seq'])) finish(['status'=>'error','msg'=>'missing sequence'],400);
$columns = [
    'lamp_id'=>'i','seq'=>'i','rtc_time'=>'s','uptime_s'=>'i','lux_ambient'=>'f',
    'lux_road'=>'f','sky_hz'=>'f','human'=>'i','vehicle'=>'i','motion'=>'i',
    'human_state'=>'i','human_dist_cm'=>'i','veh_count'=>'i','veh_dist_m'=>'i',
    'veh_speed_kmh'=>'i','veh_approaching'=>'i','lamp_pct'=>'i','lamp_duty_pct'=>'f',
    'boost'=>'i','battery_v'=>'f','lamp_ma'=>'f','lamp_fault'=>'i','temp_c'=>'f','status'=>'s'
];
$time = date('Y-m-d H:i:s');
$row = [$time];
foreach ($columns as $key=>$type) {
    $value = $_POST[$key] ?? '';
    if (!is_scalar($value) || $value === '') $value = '';
    elseif ($type !== 's' && (!is_numeric($value) || !is_finite((float)$value) ||
           ($type === 'i' && (float)(int)$value !== (float)$value))) $value = '';
    elseif ($type === 'i') $value = (string)(int)$value;
    elseif ($type === 'f') $value = (string)(float)$value;
    else $value = preg_replace('/[^A-Za-z0-9 :\-_.]/','',substr((string)$value,0,32));
    $row[] = $value;
}
$written = appendSirajRow(__DIR__.'/siraj_readings.csv',array_merge(['server_time'],array_keys($columns)),$row,$reference);
$result = ['status'=>$written?'ok':'error','lamp_id'=>$lamp_id,
           'sheet'=>$written?'ok':'cannot write siraj_readings.csv','database'=>''];

if (!$written) finish($result + ['prediction_status'=>'csv_failed'],503);
$result['seq'] = (int)$_POST['seq'];
try {
    require_once __DIR__.'/siraj_client.php';
    $prediction = sirajPredict($reference + ['lamp_id'=>$lamp_id,'seq'=>$result['seq']]);
    $command = ['prediction_status'=>'ok','pwm'=>$prediction['pwm'],'model_id'=>$prediction['model_id']];
} catch (Throwable $e) {
    error_log('Siraj CSV inference: '.$e->getMessage());
    $command = ['prediction_status'=>'unavailable'];
}
function updateDatabase($lamp_id) {
// Local MAMP defaults from the existing installation; optional environment overrides.
if (!extension_loaded('mysqli')) return ['database'=>'mysqli unavailable'];
mysqli_report(MYSQLI_REPORT_OFF);
$password = getenv('SIRAJ_DB_PASS');
$conn = @new mysqli(getenv('SIRAJ_DB_HOST') ?: 'localhost', getenv('SIRAJ_DB_USER') ?: 'root',
                   $password === false ? 'root' : $password, getenv('SIRAJ_DB_NAME') ?: 'siraj',
                   (int)(getenv('SIRAJ_DB_PORT') ?: 3306));
if ($conn->connect_errno) {
    error_log('Siraj MySQL: '.$conn->connect_error);
    return ['database'=>'connect failed'];
}
$conn->set_charset('utf8mb4');
$old = (float)($_POST['lux'] ?? 0);
$ambient = max(0.0,(float)($_POST['lux_ambient'] ?? $old));
$road = max(0.0,(float)($_POST['lux_road'] ?? $old));
$motion = !empty($_POST['motion']) ? 1 : 0;
$status = strtolower(trim((string)($_POST['status'] ?? ''))) === 'on' ? 'on' : 'off';
$lat = (float)($_POST['lat'] ?? 0);
$lng = (float)($_POST['lng'] ?? 0);

$stmt = $conn->prepare('UPDATE lamp SET Lux_Value = ?, Status = ? WHERE LampID = ?');
if ($stmt) {
    $stmt->bind_param('dsi',$road,$status,$lamp_id);
    $stmt->execute();
    $stmt->close();
}
$stmt = $conn->prepare('INSERT INTO lampreading (LampID, ambientLight, motionDetected) VALUES (?, ?, ?)');
if (!$stmt || !$stmt->bind_param('idi',$lamp_id,$ambient,$motion) || !$stmt->execute()) {
    error_log('Siraj MySQL insert: '.$conn->error);
    $conn->close();
    return ['database'=>'insert failed'];
}
$stmt->close();
$result = ['database'=>'ok'];

// Area metadata is maintained separately; no external HTTP call on the control path.

$conn->close();
$result += ['lux_ambient'=>$ambient,'lux_road'=>$road,'motion'=>$motion,'lamp_status'=>$status];
return $result;
}
try { $result = array_merge($result,updateDatabase($lamp_id)); }
catch (Throwable $e) { $result['database']='failed'; error_log($e->getMessage()); }
$result += $command;
if (isset($_POST['seq'])) $result['seq'] = (int)$_POST['seq'];
if ($command['prediction_status'] === 'ok') {
    $logged = appendSirajRow(__DIR__.'/siraj_commands.csv',
        ['server_time','lamp_id','seq','reported_lamp_pct','requested_pwm','model_id'],
        [$time,$lamp_id,$result['seq'] ?? '',$_POST['lamp_pct'],$command['pwm'],$command['model_id']]);
    $result['command_log'] = $logged ? 'ok' : 'write_failed';
}
finish($result);

<?php
// Include this helper in update_lamp.php after parsing a complete sensor reading.
function sirajPredict(array $reading): array {
    $body = json_encode($reading, JSON_THROW_ON_ERROR);
    $ctx = stream_context_create(['http' => [
        'method' => 'POST', 'header' => "Content-Type: application/json\r\n",
        'content' => $body, 'timeout' => 1.5, 'ignore_errors' => true
    ]]);
    $reply = @file_get_contents('http://127.0.0.1:8765/predict-csv', false, $ctx);
    if ($reply === false || !preg_match('/^HTTP\/\S+ 200\b/', $http_response_header[0] ?? '')) {
        throw new RuntimeException('Siraj prediction unavailable');
    }
    $command = json_decode($reply, true, 512, JSON_THROW_ON_ERROR);
    if (!isset($command['pwm']) || !is_numeric($command['pwm']) ||
        $command['pwm'] < 0 || $command['pwm'] > 100) {
        throw new RuntimeException('Invalid Siraj PWM command');
    }
    return $command;
}

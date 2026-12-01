<?php
// ================================================================
//  SIRAJ — Light Pollution Heatmap (data side)
//
//  The heatmap is drawn per AREA with the same level shown on the area
//  badge (Area.Pollution_level), which the rule-based classification
//  derives from the latest weekly average ambient illuminance
//  (weekly_reading.AvgAmbient, BH1750 lux).
//  Each area is painted with ONE fixed color for its level:
//      Low    : lux <= 6       -> green
//      Medium : 6 < lux <= 20  -> amber
//      High   : lux > 20       -> red
//  The glow is placed on the area center and on every lamp in the area,
//  so all monitored areas appear on the map at the same time.
// ================================================================

require_once __DIR__ . '/pollution.php';

// Latest weekly average ambient lux per area: [AreaID => lux].
function sirajAreaWeeklyAmbient(PDO $pdo): array
{
    try {
        $rows = $pdo->query('
            SELECT w.AreaID, w.AvgAmbient
              FROM weekly_reading w
              JOIN (SELECT AreaID, MAX(WeekStart) AS last_week
                      FROM weekly_reading
                     WHERE ReadingCount > 0
                     GROUP BY AreaID) m
                ON m.AreaID = w.AreaID AND m.last_week = w.WeekStart
             WHERE w.ReadingCount > 0
        ')->fetchAll();
        $out = [];
        foreach ($rows as $r) $out[(int)$r['AreaID']] = round((float)$r['AvgAmbient'], 2);
        return $out;
    } catch (Throwable $e) {
        error_log('[SIRAJ] heatmap weekly lookup failed: ' . $e->getMessage());
        return [];
    }
}

// Map stored level text onto Low | Medium | High (accepts 'Moderate' as Medium).
function sirajNormalizeLevel($level): ?string
{
    $l = strtolower(trim((string)$level));
    if ($l === 'low') return 'Low';
    if ($l === 'medium' || $l === 'moderate') return 'Medium';
    if ($l === 'high') return 'High';
    return null;
}

// Area list for the map: id, name, center, weekly average and its level.
function sirajHeatAreas(PDO $pdo, array $areas): array
{
    $avg = sirajAreaWeeklyAmbient($pdo);
    return array_map(function ($a) use ($avg) {
        $id  = (int)$a['AreaID'];
        $lux = $avg[$id] ?? null;
        return [
            'id'        => $id,
            'name'      => (string)$a['AreaName'],
            'lat'       => (float)$a['Latitude'],
            'lng'       => (float)$a['Longitude'],
            'avg_lux'   => $lux,
            // Color = the level stored in Area.Pollution_level, i.e. exactly what the area badge shows.
            // Only when no level is stored is it derived from the weekly average.
            'pollution' => sirajNormalizeLevel($a['Pollution_level'] ?? null) ?? ($lux !== null ? pollutionLevelFromLux($lux) : null),
        ];
    }, $areas);
}

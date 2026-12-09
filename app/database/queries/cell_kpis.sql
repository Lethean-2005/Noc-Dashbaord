-- Read-only hourly per-cell formulas from the supplied Grafana panel.
-- Nokia PRB MAX/10; Nokia CSSR omits M8013C93 as in that panel.
-- ZTE availability assumes hourly duration counters.

-- name: hours_huawei
SELECT 'Huawei' AS vendor, toString(toStartOfHour(toTimeZone(collecttime, 'Asia/Phnom_Penh'))) AS hour FROM NetCoreDB.huawei_4gcounter_history WHERE collecttime >= now() - INTERVAL 48 HOUR AND collecttime < toStartOfHour(now('Asia/Phnom_Penh')) AND cellname NOT IN ('', 'N/A') GROUP BY hour
FORMAT JSONEachRow

-- name: cells_huawei
WITH toDateTime({hour:String}, 'Asia/Phnom_Penh') AS start_hour
SELECT 'Huawei' AS vendor, cellname AS cell_name, extract(cellname, '\\d{4}') AS site_code,
toFloat64(((sum(C1526726740) / nullIf(sum(C1526728433), 0)) * 100)) AS prb,
toFloat64((((sum(C1526728261) - sum(C1526729005)) / nullIf((sum(C1526729015) * 0.001), 0)) / nullIf(1000000, 0))) AS dl,
toFloat64((((sum(C1526728259) - sum(C1526729415)) / nullIf((sum(C1526729416) * 0.001), 0)) / nullIf(1000000, 0))) AS ul,
toFloat64((((sum(C1526726659) / nullIf(sum(C1526726658), 0)) * (sum(C1526727544) / nullIf((sum(C1526727545) - sum(C1526739740)), 0))) * 100)) AS cssr,
toFloat64(((sum(C1526727546) / nullIf(((sum(C1526727546) + sum(C1526727547)) + sum(C1526741752)), 0)) * 100)) AS drop,
toFloat64(((sum(C1526726659) / nullIf(sum(C1526726658), 0)) * 100)) AS rrc,
toFloat64(((sum(C1526727544) / nullIf((sum(C1526727545) - sum(C1526739740)), 0)) * 100)) AS erab,
toFloat64(((sum(C1526728320) / nullIf((sum(C1526728320) + sum(C1740640372)), 0)) * 100)) AS availability
FROM NetCoreDB.huawei_4gcounter_history WHERE collecttime >= start_hour AND collecttime < start_hour + INTERVAL 1 HOUR AND cellname NOT IN ('', 'N/A') GROUP BY cellname
FORMAT JSONEachRow

-- name: hours_nokia
SELECT 'Nokia' AS vendor, toString(toStartOfHour(toTimeZone(collecttime, 'Asia/Phnom_Penh'))) AS hour FROM NetCoreDB.nokia_counter_history WHERE collecttime >= now() - INTERVAL 48 HOUR AND collecttime < toStartOfHour(now('Asia/Phnom_Penh')) AND cellname NOT IN ('', 'N/A') GROUP BY hour
FORMAT JSONEachRow

-- name: cells_nokia
WITH toDateTime({hour:String}, 'Asia/Phnom_Penh') AS start_hour
SELECT 'Nokia' AS vendor, cellname AS cell_name, extract(cellname, '\\d{4}') AS site_code,
toFloat64(max(M8011C37) / 10.0) AS prb,
toFloat64(((((((((((sum(M8012C117) + sum(M8012C119)) + sum(M8012C121)) + sum(M8012C123)) + sum(M8012C125)) + sum(M8012C127)) + sum(M8012C129)) + sum(M8012C131)) + sum(M8012C133)) / nullIf(((((((((sum(M8012C118) + sum(M8012C120)) + sum(M8012C122)) + sum(M8012C124)) + sum(M8012C126)) + sum(M8012C128)) + sum(M8012C130)) + sum(M8012C132)) + sum(M8012C134)), 0)) / nullIf(1000, 0))) AS dl,
toFloat64(((((((((((sum(M8012C91) + sum(M8012C93)) + sum(M8012C95)) + sum(M8012C97)) + sum(M8012C99)) + sum(M8012C101)) + sum(M8012C103)) + sum(M8012C105)) + sum(M8012C107)) / nullIf(((((((((sum(M8012C92) + sum(M8012C94)) + sum(M8012C96)) + sum(M8012C98)) + sum(M8012C100)) + sum(M8012C102)) + sum(M8012C104)) + sum(M8012C106)) + sum(M8012C108)), 0)) / nullIf(1000, 0))) AS ul,
toFloat64(100.0 * sum(M8013C5) / nullIf(sum(M8013C17)+sum(M8013C18)+sum(M8013C19)+sum(M8013C91)+sum(M8013C21)+sum(M8013C31)+sum(M8013C34),0) * sum(M8006C1)/nullIf(sum(M8006C0),0)) AS cssr,
toFloat64((100 * (((((((((sum(M8006C261) + sum(M8006C254)) - sum(M8006C254)) - sum(M8006C254)) - sum(M8006C254)) - sum(M8006C301)) + sum(M8006C254)) + sum(M8006C254)) + sum(M8006C313)) / nullIf(((((((((((((((sum(M8006C254) + sum(M8006C261)) + sum(M8006C6)) + sum(M8006C7)) + sum(M8006C8)) + sum(M8006C9)) + sum(M8006C277)) - sum(M8006C301)) + sum(M8006C303)) + sum(M8006C306)) + sum(M8006C254)) + sum(M8006C310)) + sum(M8006C254)) + sum(M8006C312)) + sum(M8006C313)), 0)))) AS drop,
toFloat64((100 * (sum(M8013C5) / nullIf((((((((sum(M8013C17) + sum(M8013C18)) + sum(M8013C19)) + sum(M8013C21)) + sum(M8013C31)) + sum(M8013C34)) + sum(M8013C93)) + sum(M8013C91)), 0)))) AS rrc,
toFloat64((100 * (sum(M8006C1) / nullIf(sum(M8006C0), 0)))) AS erab,
toFloat64(((sum(M8020C3) / nullIf(sum(M8020C6), 0)) * 100)) AS availability
FROM NetCoreDB.nokia_counter_history WHERE collecttime >= start_hour AND collecttime < start_hour + INTERVAL 1 HOUR AND cellname NOT IN ('', 'N/A') GROUP BY cellname
FORMAT JSONEachRow

-- name: hours_zte
SELECT 'ZTE' AS vendor, toString(toStartOfHour(toTimeZone(collecttime, 'Asia/Phnom_Penh'))) AS hour FROM NetCoreDB.zte_counter_history WHERE collecttime >= now() - INTERVAL 48 HOUR AND collecttime < toStartOfHour(now('Asia/Phnom_Penh')) AND cellname NOT IN ('', 'N/A') GROUP BY hour
FORMAT JSONEachRow

-- name: cells_zte
WITH toDateTime({hour:String}, 'Asia/Phnom_Penh') AS start_hour
SELECT 'ZTE' AS vendor, cellname AS cell_name, extract(cellname, '\\d{4}') AS site_code,
toFloat64(100.0 * (sum(C373424610) / nullIf(sum(C373424611), 0))) AS prb,
toFloat64((((sum(C374107514) * 1000) + sum(C374107515)) / nullIf(sum(C374107516), 0))) AS dl,
toFloat64((((sum(C374107517) * 1000) + sum(C374107518)) / nullIf(sum(C374107519), 0))) AS ul,
toFloat64(100.0 * ((((((((sum(C373200000) + sum(C373200004)) + sum(C373200008)) + sum(C373200012)) + sum(C373200016)) + sum(C373200120)) + sum(C373200152)) / nullIf((((((((((((((((((((((((((((sum(C373200000) + sum(C373200004)) + sum(C373200008)) + sum(C373200012)) + sum(C373200016)) + sum(C373200120)) + sum(C373200001)) + sum(C373200002)) + sum(C373200003)) + sum(C373200005)) + sum(C373200006)) + sum(C373200007)) + sum(C373200009)) + sum(C373200010)) + sum(C373200011)) + sum(C373200013)) + sum(C373200014)) + sum(C373200015)) + sum(C373200017)) + sum(C373200018)) + sum(C373200019)) + sum(C373200121)) + sum(C373200122)) + sum(C373200123)) + sum(C373200152)) + sum(C373200153)) + sum(C373200154)) + sum(C373200155)), 0)) * ((sum(C373505473) + sum(C373505481)) / nullIf((((((((((((((((sum(C373505473) + sum(C373505474)) + sum(C373505475)) + sum(C373505476)) + sum(C373505477)) + sum(C373505478)) + sum(C373505479)) + sum(C373210589)) + sum(C373505481)) + sum(C373505482)) + sum(C373505483)) + sum(C373505484)) + sum(C373505485)) + sum(C373505486)) + sum(C373505487)) + sum(C373210599)), 0)))) AS cssr,
toFloat64(100.0 * ((((((((sum(C373210381) + sum(C373210391)) + sum(C373210421)) + sum(C373210441)) + sum(C373210451)) + sum(C373210511)) + sum(C373210521)) + sum(C373505354)) / nullIf(((((sum(C373210461) + sum(C373240828)) + sum(C373505473)) + sum(C373505481)) + sum(C373546257)), 0))) AS drop,
toFloat64(100.0 * (((((((sum(C373200000) + sum(C373200004)) + sum(C373200008)) + sum(C373200012)) + sum(C373200016)) + sum(C373200120)) + sum(C373200152)) / nullIf((((((((((((((((((((((((((((sum(C373200000) + sum(C373200004)) + sum(C373200008)) + sum(C373200012)) + sum(C373200016)) + sum(C373200120)) + sum(C373200001)) + sum(C373200002)) + sum(C373200003)) + sum(C373200005)) + sum(C373200006)) + sum(C373200007)) + sum(C373200009)) + sum(C373200010)) + sum(C373200011)) + sum(C373200013)) + sum(C373200014)) + sum(C373200015)) + sum(C373200017)) + sum(C373200018)) + sum(C373200019)) + sum(C373200121)) + sum(C373200122)) + sum(C373200123)) + sum(C373200152)) + sum(C373200153)) + sum(C373200154)) + sum(C373200155)), 0))) AS rrc,
toFloat64(100.0 * ((sum(C373505473) + sum(C373505481)) / nullIf((((((((((((((((sum(C373505473) + sum(C373505474)) + sum(C373505475)) + sum(C373505476)) + sum(C373505477)) + sum(C373505478)) + sum(C373505479)) + sum(C373210589)) + sum(C373505481)) + sum(C373505482)) + sum(C373505483)) + sum(C373505484)) + sum(C373505485)) + sum(C373505486)) + sum(C373505487)) + sum(C373210599)), 0))) AS erab,
toFloat64(100.0 * (sum(C373230700)+sum(C373230706)) / 3600.0) AS availability
FROM NetCoreDB.zte_counter_history WHERE collecttime >= start_hour AND collecttime < start_hour + INTERVAL 1 HOUR AND cellname NOT IN ('', 'N/A') GROUP BY cellname
FORMAT JSONEachRow

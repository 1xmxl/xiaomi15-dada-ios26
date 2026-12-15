CREATE PERFETTO TABLE workload_runtime AS
WITH tasks AS (
  SELECT p.upid, p.pid, p.name,
         MIN(CASE WHEN t.tid != p.pid THEN s.ts END) AS workers_start
  FROM sched s JOIN thread t USING(utid) JOIN process p USING(upid)
  WHERE p.name IN ('./cpu-test', './stream-dada', './mesh-vulkan') AND s.dur > 0
  GROUP BY p.upid
)
SELECT
  CASE
    WHEN x.name = './cpu-test' AND t.tid = x.pid AND s.ts < x.workers_start THEN 'CPU single'
    WHEN x.name = './cpu-test' AND t.tid != x.pid THEN 'CPU seven threads'
    WHEN x.name = './stream-dada' THEN 'STREAM'
    WHEN x.name = './mesh-vulkan' AND t.tid = x.pid THEN 'Vulkan submitting'
  END AS workload,
  x.pid, s.cpu, CASE WHEN s.cpu < 6 THEN 0 ELSE 6 END AS policy, s.ts, s.dur
FROM sched s JOIN thread t USING(utid) JOIN tasks x USING(upid)
WHERE s.dur > 0;

CREATE PERFETTO TABLE cluster_frequency AS
SELECT tr.cpu AS policy, c.ts,
       lead(c.ts, 1, trace_end()) OVER (PARTITION BY tr.cpu ORDER BY c.ts) AS end_ts, c.value AS khz
FROM counter c JOIN cpu_counter_track tr ON c.track_id = tr.id
WHERE tr.name = 'cpufreq' AND tr.cpu IN (0, 6);

SELECT r.workload, r.policy, round(sum(r.dur) / 1e6, 1) AS cpu_ms,
       round(100.0 * sum(r.dur) / totals.total_ns, 1) AS pct_workload_cpu_time
FROM workload_runtime r
JOIN (SELECT workload, sum(dur) AS total_ns FROM workload_runtime GROUP BY workload) totals
USING(workload)
WHERE r.workload IS NOT NULL
GROUP BY r.workload, r.policy ORDER BY r.workload, r.policy;

WITH running_freq AS (
  SELECT r.workload, r.policy, f.khz, min(r.ts + r.dur, f.end_ts) - max(r.ts, f.ts) AS ns
  FROM workload_runtime r
  JOIN cluster_frequency f ON f.policy = r.policy AND f.ts < r.ts + r.dur AND f.end_ts > r.ts
  WHERE r.workload IS NOT NULL
)
SELECT workload, policy, round(sum(ns) / 1e6, 1) AS sampled_cpu_ms,
       round(sum(ns * khz) / sum(ns) / 1e6, 2) AS mean_running_ghz,
       round(max(khz) / 1e6, 2) AS max_ghz
FROM running_freq GROUP BY workload, policy ORDER BY workload, policy;

WITH gpu_window AS (
  SELECT min(ts) AS start_ts, max(ts + dur) AS end_ts
  FROM workload_runtime WHERE workload = 'Vulkan submitting'
)
SELECT extract_arg(f.arg_set_id, 'bus') AS bus_level,
       count(*) AS changes,
       min(extract_arg(f.arg_set_id, 'pwrlevel')) AS min_power_level,
       max(extract_arg(f.arg_set_id, 'pwrlevel')) AS max_power_level,
       min(extract_arg(f.arg_set_id, 'avg_bw')) AS min_avg_bw_raw,
       max(extract_arg(f.arg_set_id, 'avg_bw')) AS max_avg_bw_raw
FROM ftrace_event f, gpu_window w
WHERE f.name = 'kgsl_buslevel' AND f.ts BETWEEN w.start_ts AND w.end_ts
GROUP BY bus_level ORDER BY bus_level;

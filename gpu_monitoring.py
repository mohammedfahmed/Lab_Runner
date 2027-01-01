"""Repair and verify the dedicated course stack's GPU metrics integration."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import time


CHECK_SHELL = r'''
# C01.1 intentionally omits monitoring. A later monitoring lab must repair the
# exporter discovery resource after installing the Prometheus Operator CRDs.
if [[ "${CLUSTER_HAS_GPU:-0}" == 1 ]]; then
  if [[ -z "${RUNNER_PLATFORM_COMPONENTS:-}" || ",${RUNNER_PLATFORM_COMPONENTS}," == *",monitoring,"* ]]; then
    METRICS_ARGS=()
    [[ "${INSTALL_PLATFORM:-0}" != 1 ]] || METRICS_ARGS+=(--ensure)
    python "$RUNNER_GPU_MONITORING" "${METRICS_ARGS[@]}" --out "$OUT/artifacts/dcgm-scrape.json"
  fi
fi
'''

NAMESPACE = 'gpu-operator'
EXPORTER = 'nvidia-dcgm-exporter'
PROMETHEUS = '/api/v1/namespaces/monitoring/services/http:kps-kube-prometheus-stack-prometheus:9090/proxy'


def command(args, run=subprocess.run, payload=None):
    kwargs = dict(text=True, capture_output=True, timeout=20)
    if payload is not None:
        kwargs['input'] = json.dumps(payload)
    p = run(['kubectl', *args], **kwargs)
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or p.stdout.strip() or 'kubectl check failed')
    return p.stdout


def ensure_monitor(run=subprocess.run):
    """Create a missing canonical monitor; retain an existing monitor unchanged.

    The course stack discovers monitors in every namespace. Creating the missing
    resource explicitly also handles an operator that skipped it before the CRD
    existed. The ClusterPolicy remains its owner for normal operator lifecycle.
    """
    command(['get', 'crd', 'servicemonitors.monitoring.coreos.com'], run)
    policy = json.loads(command(['get', 'clusterpolicy', 'cluster-policy', '-o', 'json'], run))
    service = json.loads(command(['-n', NAMESPACE, 'get', 'service', EXPORTER, '-o', 'json'], run))
    labels = service['metadata'].get('labels', {})
    ports = [p for p in service['spec']['ports'] if p.get('port') == 9400 and p.get('name')]
    if not labels or len(ports) != 1:
        raise RuntimeError('Cannot identify the DCGM exporter Service selector/metrics port')
    command(['patch', 'clusterpolicy', 'cluster-policy', '--type=merge', '-p',
             json.dumps({'spec': {'dcgmExporter': {'serviceMonitor': {'enabled': True}}}})], run)
    existing = command(['-n', NAMESPACE, 'get', 'servicemonitor', EXPORTER,
                        '--ignore-not-found', '-o', 'json'], run)
    if existing.strip():
        return
    monitor = {
        'apiVersion': 'monitoring.coreos.com/v1', 'kind': 'ServiceMonitor',
        'metadata': {'name': EXPORTER, 'namespace': NAMESPACE,
                     'labels': {'app': EXPORTER, 'release': 'kps'},
                     'ownerReferences': [{'apiVersion': 'nvidia.com/v1', 'kind': 'ClusterPolicy',
                                          'name': policy['metadata']['name'],
                                          'uid': policy['metadata']['uid'], 'controller': True,
                                          'blockOwnerDeletion': True}]},
        'spec': {'selector': {'matchLabels': labels},
                 'namespaceSelector': {'matchNames': [NAMESPACE]},
                 'endpoints': [{'port': ports[0]['name'], 'interval': '15s', 'honorLabels': True}]},
    }
    try:
        command(['create', '-f', '-'], run, monitor)
    except RuntimeError:
        # The GPU Operator can create the same monitor concurrently. Accept only
        # a now-existing object; all other creation errors remain failures.
        command(['-n', NAMESPACE, 'get', 'servicemonitor', EXPORTER], run)


def wait_for_metrics(timeout=180, run=subprocess.run, sleep=time.sleep, clock=time.monotonic):
    end = clock() + timeout
    while True:
        try:
            targets = json.loads(command(['get', '--raw', PROMETHEUS + '/api/v1/targets'], run))
            if targets.get('status') != 'success':
                raise RuntimeError('Prometheus targets API did not return success')
            selected = [t for t in targets.get('data', {}).get('activeTargets', [])
                        if (t.get('labels', {}).get('namespace') == NAMESPACE
                            and t.get('labels', {}).get('service') == EXPORTER)
                        or ('serviceMonitor/' + NAMESPACE + '/' + EXPORTER + '/') in t.get('scrapePool', '')]
            if not selected or any(t.get('health') != 'up' for t in selected):
                raise RuntimeError('DCGM exporter target is missing or not UP in Prometheus')
            metrics = json.loads(command(['get', '--raw', PROMETHEUS + '/api/v1/query?query=DCGM_FI_DEV_GPU_UTIL'], run))
            rows = metrics.get('data', {}).get('result', [])
            if metrics.get('status') != 'success' or not rows or not all(math.isfinite(float(r['value'][1])) for r in rows):
                raise RuntimeError('Prometheus has no finite DCGM_FI_DEV_GPU_UTIL samples')
            return {'status': 'PASSED', 'up_exporter_targets': len(selected),
                    'metric': 'DCGM_FI_DEV_GPU_UTIL', 'metric_series': len(rows)}
        except (RuntimeError, ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
            last = str(exc)
        if clock() >= end:
            raise RuntimeError('GPU metrics verification timed out: ' + last)
        sleep(min(5, max(0, end - clock())))


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('--ensure', action='store_true', help='Repair missing discovery resources in the dedicated course stack')
    p.add_argument('--timeout', type=int, default=180)
    p.add_argument('--out', type=Path)
    args = p.parse_args(argv)
    if args.timeout <= 0:
        p.error('Timeout must be positive')
    try:
        if args.ensure:
            ensure_monitor()
        result = wait_for_metrics(args.timeout)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result))
        return 0
    except (RuntimeError, ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
        print('FAIL ' + str(exc))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

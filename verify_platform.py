"""Read-only acceptance checks for just the platform components a lab needs."""
import argparse
import json
import subprocess


DEPLOYMENTS = {
    'cert-manager': [('cert-manager','deploy/cert-manager-webhook')],
    'kueue': [('kueue-system','deploy/kueue-controller-manager')],
    'kyverno': [('kyverno','deploy/kyverno-admission-controller')],
    'argocd': [('argocd','deploy/argocd-server')],
    'rollouts': [('argo-rollouts','deploy/argo-rollouts')],
    'keda': [('keda','deploy/keda-operator')],
    'kserve': [('kserve','deploy/kserve-controller-manager')],
    'shared': [('mlops','deploy/mlflow'),('mlops','statefulset/postgres')],
    'kfp': [('kubeflow','deploy/ml-pipeline')],
    'eso': [('external-secrets','deploy/external-secrets')],
    'strimzi': [('kafka','deploy/strimzi-cluster-operator')],
    'envoy-gateway': [('envoy-gateway-system','deploy/envoy-gateway')],
    'gpu-operator': [('gpu-operator','deploy/gpu-operator')],
}


def verify(components, require_gpu=False, run=subprocess.run):
    def command(args):
        p = run(['kubectl',*args],text=True,capture_output=True,timeout=210)
        if p.returncode:
            raise RuntimeError(p.stderr.strip() or p.stdout.strip() or 'kubectl check failed')
        return p.stdout
    nodes = json.loads(command(['get','nodes','-o','json']))['items']
    ready = [n for n in nodes if any(c.get('type')=='Ready' and c.get('status')=='True' for c in n.get('status',{}).get('conditions',[]))]
    if not ready:
        raise RuntimeError('No Ready Kubernetes node')
    if require_gpu and not any(int(n.get('status',{}).get('allocatable',{}).get('nvidia.com/gpu','0')) and not n.get('metadata',{}).get('labels',{}).get('nvidia.com/gpu.product','').upper().startswith('FAKE') for n in ready):
        raise RuntimeError('No Ready node advertises a physical GPU; execution is checked by the lab workloads')
    for component in components:
        if component == 'monitoring':
            pods=json.loads(command(['-n','monitoring','get','pods','-l','app.kubernetes.io/name=prometheus','-o','json']))['items']
            if not any(any(c.get('type')=='Ready' and c.get('status')=='True' for c in p.get('status',{}).get('conditions',[])) for p in pods):
                raise RuntimeError('No Ready Prometheus pod')
        else:
            if component not in DEPLOYMENTS:
                raise ValueError('Unknown platform component: '+component)
            # CPU kind does not install GPU Operator; only require it in the GPU profile.
            if component == 'gpu-operator' and not require_gpu:
                continue
            for namespace, resource in DEPLOYMENTS[component]:
                command(['-n',namespace,'rollout','status',resource,'--timeout=180s'])
        print('PASS '+component)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--components',required=True)
    p.add_argument('--gpu',action='store_true')
    args=p.parse_args()
    try:
        verify([c for c in args.components.split(',') if c],args.gpu)
    except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
        print('FAIL '+str(exc))
        return 1
    return 0


if __name__=='__main__':raise SystemExit(main())

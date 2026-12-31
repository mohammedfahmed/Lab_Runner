"""Pure planning helpers for independent labs; no probes, files or installations."""
from __future__ import annotations

import ast
import copy
import re


MODEL_PRODUCER = 'C03.1.parallel-hpo-confirm-export'
VALUE_PRODUCERS = {
    'PROBE_IMAGE': 'C01.1.publish-probe',
    'COURSE_IMAGE': 'PLATFORM.course-image',
    'COURSE_GPU_IMAGE': 'PLATFORM.gpu-image',
    'LOCAL_GPU_IMAGE': 'PLATFORM.local-gpu-image',
    'GPU_PYTHON': 'PLATFORM.local-gpu-python-tools',
}
TENANCY = '''
kubectl apply -f labs/C01.1-gpu-container-isolation/manifests/00-namespaces.yaml \
  -f labs/C01.1-gpu-container-isolation/manifests/10-quota.yaml \
  -f labs/C01.1-gpu-container-isolation/manifests/20-kueue.yaml \
  -f labs/C01.1-gpu-container-isolation/manifests/30-priority.yaml \
  -f labs/C01.1-gpu-container-isolation/manifests/40-networkpolicy.yaml
'''


def normalized_labs(labs, known):
    result = list(dict.fromkeys(str(x).upper() for x in (labs or ['ALL'])))
    if 'ALL' in result:
        if len(result) != 1:
            raise ValueError('--lab all cannot be combined with individual labs')
        return list(known)
    bad = set(result) - set(known)
    if bad:
        raise ValueError('Unknown lab: ' + ', '.join(sorted(bad)))
    return result


def ordered(workflow):
    by_id = {s['id']: s for s in workflow}
    done, active, output = set(), set(), []
    def visit(name):
        if name in done:
            return
        if name not in by_id:
            raise ValueError('Unknown prerequisite step: ' + name)
        if name in active:
            raise ValueError('Workflow dependency cycle: ' + name)
        active.add(name)
        step = by_id[name]
        refs = step.get('deps', []) + step.get('after', [])
        refs += [d for group in step.get('needs_one', []) for d in group]
        for dep in refs:
            visit(dep)
        active.remove(name)
        done.add(name)
        output.append(step)
    for step in workflow:
        visit(step['id'])
    return output


def dependency_graph(workflow):
    """Make shared services and generated artifacts explicit for fresh checkouts."""
    steps = copy.deepcopy(workflow)
    for s in steps:
        deps = s.setdefault('deps', [])
        reqs = s.get('requires', [])
        if 'cap:kubernetes' in reqs and s['id'] != 'PLATFORM.bootstrap':
            deps.append('PLATFORM.bootstrap')
        if any(r.startswith('file:$CODE/artifacts/candidates/baseline/') for r in reqs):
            deps.append(MODEL_PRODUCER)
        for req in reqs:
            kind, _, value = req.partition(':')
            if kind in {'value', 'any-value'}:
                for v in value.split(','):
                    producer = VALUE_PRODUCERS.get(v)
                    if producer and producer != s['id']:
                        deps.append(producer)
        if 'tool:serve' in reqs:
            deps.append('PLATFORM.ray-dependencies')
        # These shell consumers need the model although v3.0 omitted its file requirement.
        if s['id'] == 'C04.1.candidate-and-gates':
            deps.append(MODEL_PRODUCER)
        if s['id'] == 'C01.1.publish-probe':
            s['needs_one'] = [['C01.1.cpu-container-runtime', 'C01.1.gpu-container-runtime']]
        if s['id'] == 'X2.allam-gpu-staging-tokenizers':
            deps.append('C07.1.stage-cluster-model-adapters')
        if s['id'] == 'PLATFORM.bootstrap':
            s['shell'] += '\n' + TENANCY
        s['deps'] = list(dict.fromkeys(deps))
    return ordered(steps)


def select_workflow(workflow, targets):
    by_id = {s['id']: s for s in workflow}
    selected = set()
    def include(name):
        if name in selected:
            return
        if name not in by_id:
            raise ValueError('Unknown prerequisite step: ' + name)
        selected.add(name)
        s = by_id[name]
        for dep in s.get('deps', []) + s.get('after', []):
            include(dep)
        for group in s.get('needs_one', []):
            for dep in group:
                include(dep)
    for s in workflow:
        if s['lab'] in targets:
            include(s['id'])
    # Preserve cleanup for a prerequisite which temporarily changes shared quota.
    if 'C07.1.stage-cluster-model-adapters' in selected:
        include('C07.1.restore-sandbox-quota')
    result = []
    for s in workflow:
        if s['id'] in selected:
            s = copy.deepcopy(s)
            s['selection_role'] = 'requested' if s['lab'] in targets else 'setup' if s['lab'] == 'PLATFORM' else 'prerequisite'
            result.append(s)
    return result


def scope_needs(workflow):
    req = {r for s in workflow for r in s.get('requires', [])}
    tools = {r[5:] for r in req if r.startswith('tool:')}
    shell = '\n'.join(s['shell'] for s in workflow)
    # Also account for CLIs invoked inside a recipe without an explicit tool requirement.
    for tool in ('kind','yq','trivy','cosign','crane','kyverno','ct','argocd','k6','act','kubectl','helm','terraform','kcat'):
        if re.search(r'(?<![\w.-])' + re.escape(tool) + r'(?![\w.-])', shell):
            tools.add(tool)
    if 'argo rollouts' in shell:
        tools.add('kubectl-argo-rollouts')
    return {'docker': 'cap:docker' in req, 'cluster': 'cap:kubernetes' in req,
            'feast': any('.venv-feast' in r for r in req),
            'tools': sorted(tools), 'lab_ids': sorted({s['lab'] for s in workflow if s['lab'] != 'PLATFORM'})}


def regression_nodes(source, labs, catalog):
    """AST-only selection, including global module aliases; never imports test code."""
    tree = ast.parse(source)
    aliases = {}
    lab_ids = {row[0] for row in catalog}
    def refs(node):
        text = ast.get_source_segment(source,node) or ''
        found = {lab for lab in lab_ids if re.search(r'(?<![A-Z0-9])'+re.escape(lab)+r'(?![0-9])',text,re.I)}
        if 'capstone/' in text:
            found.add('C10.2')
        for n in ast.walk(node):
            if isinstance(n,ast.Name):
                found.update(aliases.get(n.id,set()))
        return found
    assignments = [n for n in tree.body if isinstance(n,(ast.Assign,ast.AnnAssign))]
    for _ in range(len(assignments)+1):
        changed = False
        for node in assignments:
            found = refs(node)
            targets = node.targets if isinstance(node,ast.Assign) else [node.target]
            for t in targets:
                if isinstance(t,ast.Name) and aliases.get(t.id,set()) != found:
                    aliases[t.id] = found
                    changed = True
        if not changed:
            break
    patterns = [p for lab,_,_,ps,_ in catalog if lab in labs for p in ps]
    result = []
    def visit(nodes, prefix=''):
        for node in nodes:
            if isinstance(node,ast.ClassDef):
                visit(node.body,prefix+node.name+'::')
            elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name.startswith('test'):
                qualified = (prefix+node.name).replace('::','.')
                match = any(p in qualified or p.split('.')[-1] in node.name for p in patterns)
                if refs(node) & set(labs) or match:
                    result.append(prefix+node.name)
    visit(tree.body)
    return result


def platform_components(targets, all_labs=False):
    if all_labs:
        return ''
    components = {'cert-manager','kueue','gpu-operator'}
    mapping = {
        'C01.2': {'monitoring','shared'}, 'C02.1': {'kfp','strimzi','shared'},
        'C04.2': {'kyverno','argocd','eso','shared','envoy-gateway','kserve'},
        'C05.1': {'kserve','shared'}, 'C05.2': {'envoy-gateway','shared'},
        'C08.2': {'keda','monitoring','shared'}, 'C09.1': {'monitoring','shared'},
        'C09.2': {'monitoring','shared'}, 'C10.1': {'rollouts','envoy-gateway','monitoring','shared'},
        'C10.2': {'monitoring','shared','strimzi','kfp','kserve','envoy-gateway','rollouts','keda','eso','argocd'},
    }
    for lab in targets:
        components.update(mapping.get(lab,set()))
    return ','.join(sorted(components))

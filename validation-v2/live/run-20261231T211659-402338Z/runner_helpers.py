import json, os, re, socket, sys, time, urllib.request
from pathlib import Path
command, args = sys.argv[1], sys.argv[2:]
if command == 'emit':
    key, value = args
    assert re.fullmatch(r'[A-Z][A-Z0-9_]*', key)
    p=Path(os.environ['OUT'])/'runtime-values.json'
    data=json.loads(p.read_text()) if p.exists() else {}
    data[key]=value
    tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(data)); tmp.chmod(0o600); tmp.replace(p)
elif command == 'wait-url':
    url, seconds=args; end=time.monotonic()+float(seconds)
    while True:
        try:
            with urllib.request.urlopen(url,timeout=3) as r:
                if 200 <= r.status < 300: break
        except OSError: pass
        if time.monotonic()>end: raise SystemExit('Endpoint did not become ready: '+url)
        time.sleep(1)
elif command == 'free-port':
    with socket.socket() as s: s.bind(('127.0.0.1',int(args[0])))
elif command == 'assert-json':
    data=json.loads(Path(args[0]).read_text())
    for key in args[1].split('.'):
        data=data[key]
    assert data is True, 'Required acceptance condition is not true: '+args[1]
elif command == 'reviewed-file':
    text=Path(args[0]).read_text().strip()
    assert len(text)>=80, 'Reviewed document is empty/too short'
    assert not re.search(r'\b(TODO|TBD|PLACEHOLDER)\b|<[^>]+>',text,re.I), 'Unresolved document placeholders'

elif command == 'wait-restart':
    import subprocess
    ns,pod=args; end=time.monotonic()+180
    while time.monotonic()<end:
        d=json.loads(subprocess.check_output(['kubectl','-n',ns,'get','pod',pod,'-o','json']))
        if any(c.get('restartCount',0)>=1 and c.get('ready') for c in d['status'].get('containerStatuses',[])): break
        time.sleep(2)
    else: raise SystemExit('Probe pod did not restart and become Ready')
elif command == 'wait-gpu-count':
    import subprocess
    node,minimum=args; end=time.monotonic()+180
    while time.monotonic()<end:
        d=json.loads(subprocess.check_output(['kubectl','get','node',node,'-o','json']))
        if int(d['status'].get('allocatable',{}).get('nvidia.com/gpu',0))>=int(minimum): break
        time.sleep(3)
    else: raise SystemExit('Time-sliced capacity did not appear')
elif command == 'gpu-sharing':
    rows=[]
    for line in Path(args[0]).read_text().splitlines():
        try: rows.append(json.loads(line))
        except ValueError: pass
    uuids=[g['uuid'] for r in rows for g in r.get('gpus',[])]
    assert len(uuids)>=4 and len(set(uuids))<len(uuids), 'Four workers did not demonstrate shared physical GPUs'
elif command == 'wait-port':
    port=int(args[0]); end=time.monotonic()+180
    while time.monotonic()<end:
        try:
            with socket.create_connection(('127.0.0.1',port),timeout=1): break
        except OSError: time.sleep(1)
    else: raise SystemExit('Port did not become available')
elif command == 'wait-kfp':
    import kfp
    text=Path(args[0]).read_text(); match=re.search(r'run id:\s*([a-fA-F0-9-]+)',text,re.I)
    assert match, 'Submit command did not provide an actual run ID'
    rid=match[1]; client=kfp.Client(host=args[1])
    result=client.wait_for_run_completion(rid,timeout=2400,sleep_duration=10)
    data=result.to_dict() if hasattr(result,'to_dict') else dict(result)
    state=str(data.get('state') or data.get('status') or data.get('run',{}).get('state','')).lower()
    assert state in ('succeeded','successful'), f'KFP run was not successful: {state}'
    p=Path(os.environ['OUT'])/'artifacts/kfp-completed-run.json'; p.write_text(json.dumps(data,default=str,indent=2))
    print('Completed KFP run',rid)
elif command == 'verify-orchestrator':
    d=json.loads(Path(args[0]).read_text())
    assert d['engine'] in ('kfp','airflow') and d['run_id'] and d['retry_observed']=='transform'
    ref=Path(d['retry_evidence_file']); assert ref.is_file() and ref.stat().st_size>0
    assert re.search(r'transform',ref.read_text(errors='replace'),re.I), 'No transform attempt evidence'
    from mlopslab.evidence import record
    record('C02.1','orchestrator',d,route='cluster' if d['engine']=='kfp' else 'cpu')
elif command == 'verify-camera-receipt':
    d=json.loads(Path(args[0]).read_text())
    assert d['publisher_back_at'] < d['camera2_recovered_at']
    assert d['camera1_continued'] is True and d['camera2_fps_after']>0
    assert Path(d['timestamped_frame_log']).is_file()
elif command == 'capture-adapter-digests':
    choices=[]
    for line in Path(args[0]).read_text().splitlines():
        try:
            d=json.loads(line)
            if set(['tone-formal','tone-arabic','tone-brief'])<=set(d): choices.append(d)
        except (ValueError,TypeError): pass
    assert choices and all(re.fullmatch(r'sha256:[a-f0-9]{64}',v) for v in choices[-1].values())
    p=Path(os.environ['OUT'])/'runtime-values.json'; data=json.loads(p.read_text()) if p.exists() else {}
    data['ADAPTER_DIGESTS']=json.dumps(choices[-1]); p.write_text(json.dumps(data)); p.chmod(0o600)
elif command == 'verify-agent':
    root=Path(args[0]); records={p.stem:json.loads(p.read_text())['data'] for p in root.glob('*.json') if p.stem in ('resume','permissions','task_gate')}
    assert records['resume']['duplicate_side_effects'] is False
    assert records['resume']['resumed'] is True
    assert records['permissions']['injection_blocked'] is True
    assert records['task_gate']['verdict']=='PASS'
elif command == 'verify-trace-receipt':
    d=json.loads(Path(args[0]).read_text())
    assert d['pii_trace_id'] and d['slow_trace_id'] and 100<=d['gateway_status']<600
    gateway=Path(os.environ['GATEWAY_LOG']).read_text(errors='replace')
    model=Path(os.environ['MODEL_LOG']).read_text(errors='replace')
    assert d['pii_trace_id'] in gateway and d['slow_trace_id'] in gateway and d['slow_trace_id'] in model
elif command == 'wait-alert':
    url,name,state,destination=args; end=time.monotonic()+1500
    while time.monotonic()<end:
        with urllib.request.urlopen(url+'/api/v2/alerts',timeout=10) as response: data=json.load(response)
        active=[a for a in data if a.get('labels',{}).get('alertname')==name and a.get('status',{}).get('state')=='active']
        if (state=='firing' and active) or (state=='cleared' and not active):
            Path(destination).write_text(json.dumps({'observed_at':time.time(),'state':state,'name':name,'alerts':data},indent=2)); break
        time.sleep(5)
    else: raise SystemExit('Expected alert state not observed: '+name+' '+state)
elif command == 'archive-canary':
    import shutil
    src=Path(os.environ['MLOPS_EVIDENCE_DIR'])/'C10.1/cpu/canary.json'
    d=json.loads(src.read_text())['data']; d['scenario']=args[0]
    root=Path(os.environ['OUT'])/'artifacts/cpu-canaries'; root.mkdir(exist_ok=True)
    (root/(args[0]+'.json')).write_text(json.dumps(d,indent=2))
elif command == 'verify-canaries':
    root=Path(os.environ['OUT'])/'artifacts/cpu-canaries'
    for name,want in [('none',False),('latency',True),('wrong',False),('wrong-golden',True)]:
        d=json.loads((root/(name+'.json')).read_text())
        assert d['aborted'] is want and d['stable_healthy_after'] is True, 'Unexpected canary outcome: '+name
elif command == 'verify-stream':
    d=json.loads(Path(args[0]).read_text())
    assert d['delivered']==d['enqueued'] and d['failed']==0 and d['outstanding']==0
    assert d['lost']==0 and d['duplicates_after_dedup']==0
    assert Path(d['producer_log']).is_file() and Path(d['consumer_log']).is_file()
elif command == 'set-max-loras':
    import yaml
    docs=list(yaml.safe_load_all(Path(args[0]).read_text()))
    for d in docs:
        if d and d.get('kind')=='Deployment':
            c=d['spec']['template']['spec']['containers'][0]
            c['args']=[x for x in c['args'] if not x.startswith('--max-loras=')]+['--max-loras='+args[1]]
    print(yaml.safe_dump_all(docs))
elif command == 'restore-quota':
    import subprocess
    d=json.loads(Path(args[0]).read_text()); d.pop('status',None)
    d['metadata']={k:v for k,v in d['metadata'].items() if k in ('name','namespace','labels','annotations')}
    subprocess.run(['kubectl','apply','-f','-'],input=json.dumps(d),text=True,check=True)
elif command == 'verify-gpu-ladder':
    d=json.loads(Path(args[0]).read_text()); lanes=d['lanes']
    assert any(l['ep']=='CUDA' and 'CUDAExecutionProvider' in l['active_providers'] for l in lanes), 'CUDA did not execute'
    assert any(l['ep']=='TensorRT' and 'TensorrtExecutionProvider' in l['active_providers'] for l in lanes), 'TensorRT did not execute'
elif command == 'verify-gpu-training':
    for filename in args:
        d=json.loads(Path(filename).read_text())
        assert str(d['device']).startswith('cuda') and d['world_size']>=2, 'GPU training fell back to CPU or one process'
elif command == 'verify-dsr':
    d=json.loads(Path(args[0]).read_text())['data']
    assert len(d['stores'])>=4 and all(v['rows']==0 for v in d['stores'].values())
elif command == 'record-demo':
    d=json.loads(Path(args[0]).read_text())
    from mlopslab.evidence import record
    required=['trace_id','model_version','prompt_version','corpus_snapshot','deck']
    assert all(isinstance(d.get(k),str) and d[k].strip() for k in required)
    assert d['trace_id'] in Path(d['request_log']).read_text(errors='replace')
    assert Path(d['demo_recording']).is_file() and Path(d['demo_recording']).stat().st_size>0
    record('capstone','demo',d)
elif command == 'cluster-soak':
    import subprocess
    url,selector=args; ns=os.environ['SOAK_NAMESPACE']; out=Path(os.environ['OUT'])/'artifacts'; event=out/'soak-event.json'
    def get_pods():
        return json.loads(subprocess.check_output(['kubectl','-n',ns,'get','pods','-l',selector,'-o','json']))['items']
    def ready(p):
        return not p['metadata'].get('deletionTimestamp') and any(c['type']=='Ready' and c['status']=='True' for c in p.get('status',{}).get('conditions',[]))
    initial=[p for p in get_pods() if ready(p)]
    assert len(initial)>=2, 'Soak disruption requires at least two ready replicas'
    start=time.monotonic()
    proc=subprocess.Popen([sys.executable,'capstone/tools/soak_report.py','--url',url,'--rps','50','--minutes','30','--disruption','replica-deleted','--event',str(event),'--record'])
    try:
        while time.monotonic()-start<900:
            assert proc.poll() is None, 'Soak process exited before disruption'
            time.sleep(1)
        old_uids={p['metadata']['uid'] for p in initial}; victim=initial[0]
        deleted_at=time.time()
        subprocess.run(['kubectl','-n',ns,'delete','pod',victim['metadata']['name'],'--wait=false'],check=True)
        observations=[]; replacement=None; end=time.monotonic()+600
        while time.monotonic()<end:
            pods=get_pods(); observations.append({'at':time.time(),'pods':[{'name':p['metadata']['name'],'uid':p['metadata']['uid'],'ready':ready(p)} for p in pods]})
            new=[p for p in pods if ready(p) and p['metadata']['uid'] not in old_uids]
            if new: replacement=new[0]; break
            time.sleep(2)
        assert replacement, 'No Ready replacement pod observed during soak'
        log=out/'soak-recovery-observations.json'; log.write_text(json.dumps(observations,indent=2))
        event.write_text(json.dumps({'deleted_at':deleted_at,'recovered_at':time.time(),'deleted_uid':victim['metadata']['uid'],
                                    'replacement_uid':replacement['metadata']['uid'],'evidence_ref':str(log)},indent=2))
        assert proc.wait(timeout=1000)==0, 'Soak acceptance failed'
    finally:
        if proc.poll() is None: proc.terminate(); proc.wait(timeout=10)
    d=json.loads((Path(os.environ['MLOPS_EVIDENCE_DIR'])/'capstone/soak.json').read_text())['data']
    assert d['resilience_passed'] is True
elif command == 'cluster-canary':
    import importlib.util, subprocess, yaml
    root=Path(os.environ['CODE']); lab=root/'labs/C10.1-canary-rollback'; ns='team-a-staging'; out=Path(os.environ['OUT'])/'artifacts'
    def call(*cmd,**kw): return subprocess.check_output(list(cmd),text=True,**kw)
    def kube(*cmd): return call('kubectl','-n',ns,*cmd)
    def obj(): return json.loads(kube('get','rollout','intent','-o','json'))
    def apply(text): subprocess.run(['kubectl','apply','-f','-'],input=text,text=True,check=True)
    image=args[0]
    arch=json.loads(call('kubectl','get','nodes','-o','json'))['items'][0]['status']['nodeInfo']['architecture']
    apply((lab/'rollouts/plugin-config.yaml').read_text().replace('linux-amd64','linux-'+arch))
    subprocess.run(['kubectl','-n','argo-rollouts','rollout','restart','deploy/argo-rollouts'],check=True)
    apply((lab/'rollouts/gateway.yaml').read_text()); apply((lab/'rollouts/podmonitor.yaml').read_text())
    spec=yaml.safe_load((lab/'rollouts/rollout.yaml').read_text().replace('COURSE_IMAGE_DIGEST',image))
    spec['spec']['replicas']=int(os.environ.get('REPLICAS','2'))
    sys.path.insert(0,str(lab/'tools')); import release
    server=spec['spec']['template']['spec']['containers'][0]
    spec['spec']['template']['metadata']['annotations'][release.TUPLE]=release.annotation(image,'1',server)
    apply(yaml.safe_dump(spec))
    for name in ['services-route.yaml','analysis-template.yaml']:
        apply((lab/'rollouts'/name).read_text().replace('COURSE_IMAGE_DIGEST',image))
    def until(want,seconds=1200):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            d=obj(); status=d.get('status',{}); phase=status.get('phase','')
            if phase==want: return d
            if want=='Healthy' and status.get('pauseConditions'):
                subprocess.run(['kubectl','argo','rollouts','promote','intent','-n',ns],check=True)
            if want=='Degraded' and (status.get('abort') or any(c.get('reason')=='RolloutAborted' for c in status.get('conditions',[]))): return d
            time.sleep(3)
        raise RuntimeError('Rollout did not reach '+want)
    until('Healthy')
    svc=json.loads(call('kubectl','-n','envoy-gateway-system','get','svc','-l','gateway.envoyproxy.io/owning-gateway-name=inference','-o','json'))['items'][0]['metadata']['name']
    with socket.socket() as s: s.bind(('127.0.0.1',8081))
    pf=subprocess.Popen(['kubectl','-n','envoy-gateway-system','port-forward','svc/'+svc,'8081:80'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    load=None
    try:
        end=time.monotonic()+120
        while time.monotonic()<end:
            try:
                with socket.create_connection(('127.0.0.1',8081),timeout=1): break
            except OSError: time.sleep(1)
        else: raise RuntimeError('Gateway forwarding did not start')
        load=subprocess.Popen(['k6','run','-e','URL=http://127.0.0.1:8081/v1/predict',str(lab/'k6/canary.js')])
        # All releases call the upstream governance gate before atomic patching.
        def ship(version,latency=0,fraction=0,wrong=0):
            subprocess.run([sys.executable,str(lab/'tools/release.py'),str(version),str(latency),str(fraction),str(wrong)],cwd=lab,
                           env={**os.environ,'DEMO_FAULTS':'1'},check=True)
        ship(2); until('Healthy')
        def measure_recovery():
            started=time.monotonic(); end=started+600
            while time.monotonic()<end:
                route=json.loads(kube('get','httproute','intent','-o','json'))
                weights={r['name']:r.get('weight',1) for rule in route['spec'].get('rules',[]) for r in rule.get('backendRefs',[])}
                status=obj().get('status',{})
                if weights.get('intent-stable')==100 and weights.get('intent-canary')==0 and status.get('readyReplicas',0)>=1:
                    return time.monotonic()-started
                time.sleep(2)
            raise RuntimeError('Stable traffic recovery was not observed')
        ship(1,200,.2,0); aborted=until('Degraded')
        rollback=measure_recovery()
        subprocess.run([sys.executable,str(lab/'tools/record_cluster.py'),'--rollback-seconds',str(rollback)],cwd=lab,check=True)
        (out/'cluster-aborted-rollout.json').write_text(json.dumps(aborted,indent=2))
        # Keep the failed AnalysisRuns and restore a healthy template as a new revision.
        ship(1); until('Healthy')
        ship(2,0,0,.3); until('Healthy')
        ship(1); until('Healthy')
        apply((lab/'rollouts/analysis-template-quality.yaml').read_text().replace('COURSE_IMAGE_DIGEST',image))
        subprocess.run(['kubectl','-n',ns,'patch','rollout','intent','--type=json','-p',json.dumps([{'op':'add','path':'/spec/strategy/canary/analysis/templates/-','value':{'templateName':'intent-canary-quality'}}])],check=True)
        ship(2,0,0,.3); until('Degraded')
        (out/'cluster-quality-rejection.json').write_text(json.dumps(obj(),indent=2))
        # Re-archive the current revision before restoring the good stable release.
        quality_rollback=measure_recovery()
        subprocess.run([sys.executable,str(lab/'tools/record_cluster.py'),'--rollback-seconds',str(quality_rollback)],cwd=lab,check=True)
        ship(1); until('Healthy')
    finally:
        if load and load.poll() is None: load.terminate(); load.wait(timeout=10)
        if pf.poll() is None: pf.terminate(); pf.wait(timeout=10)
else:
    raise SystemExit('Unknown helper: '+command)


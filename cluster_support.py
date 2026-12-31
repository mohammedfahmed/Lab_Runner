"""Docker arguments for a CPU-only K3s worker inside the dedicated lab VM."""
def cpu_agent_command(state, gateway, version):
    # Token bytes never appear in arguments, logs, reports or shell expansion.
    return ['docker','run','-d','--name','tahakom-k3s-cpu','--hostname','tahakom-cpu',
            '--label','tahakom.setup=k3s','--privileged','--restart','unless-stopped',
            '--network','tahakom-k3s-cpu','--add-host','tahakom-server.internal:'+gateway,
            '--tmpfs','/run','--tmpfs','/var/run','--ulimit','nofile=65535:65535',
            '-e','NVIDIA_VISIBLE_DEVICES=void',
            '-v',str(state/'k3s-agent-token.private')+':/run/secrets/agent-token:ro',
            '-v',str(state/'cpu-registries.yaml')+':/etc/rancher/k3s/registries.yaml:ro',
            '-v','tahakom-k3s-cpu-data:/var/lib/rancher/k3s',
            'rancher/k3s:'+version.replace('+','-'),
            'agent','--server','https://tahakom-server.internal:6443',
            '--token-file','/run/secrets/agent-token','--node-name','tahakom-cpu',
            '--node-label','course.mlops/pool=cpu',
            '--node-label','nvidia.com/gpu.deploy.operands=false']

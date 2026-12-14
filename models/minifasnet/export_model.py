"""Export official MiniFASNetV2 to ONNX and verify identical-input CPU outputs.
Use an environment with torch and install dependencies to models/export_deps.
No face images or user templates are read by this script.
"""
from pathlib import Path
import sys, json, hashlib, importlib.util
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'models/export_deps'))
import numpy as np
import torch
import onnx
import onnxruntime as ort

upstream=root/'models/minifasnet/upstream'
spec=importlib.util.spec_from_file_location('upstream_minifasnet',upstream/'MiniFASNet.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
model=module.MiniFASNetV2(conv6_kernel=(5,5)).cpu().eval()
checkpoint=upstream/'2.7_80x80_MiniFASNetV2.pth'
state=torch.load(checkpoint,map_location='cpu',weights_only=True)
state={key.removeprefix('module.'):value for key,value in state.items()}
model.load_state_dict(state,strict=True)
assets=root/'app/src/main/assets'
output=assets/'minifasnet_v2.onnx'
torch.set_num_threads(2)
torch.onnx.export(model,torch.zeros(1,3,80,80),str(output),input_names=['input'],output_names=['logits'],opset_version=17,dynamo=False)
onnx.checker.check_model(onnx.load(output))
session=ort.InferenceSession(str(output),providers=['CPUExecutionProvider'])
y,x=np.indices((80,80))
gradient=np.stack([((x*3+y*5+c*71)%256).astype(np.float32) for c in range(3)])[None]
rng=np.random.default_rng(20261028)
fixtures={'black':np.zeros((1,3,80,80),dtype=np.float32),'gray':np.full((1,3,80,80),128,dtype=np.float32),'gradient':gradient,'random':rng.integers(0,256,(1,3,80,80)).astype(np.float32)}
results=[]
for name,data in fixtures.items():
    with torch.inference_mode(): reference=model(torch.from_numpy(data)).numpy()
    actual=session.run(None,{'input':data})[0]
    np.testing.assert_allclose(actual,reference,rtol=1e-4,atol=1e-4)
    probability=np.exp(actual-actual.max(axis=1,keepdims=True)); probability/=probability.sum(axis=1,keepdims=True)
    results.append({'fixture':name,'max_abs_error':float(np.abs(actual-reference).max()),'logits':actual[0].tolist(),'probabilities':probability[0].tolist()})
metadata={'model':'MiniFASNetV2','upstream_revision':(root/'models/minifasnet/upstream-revision.txt').read_text(encoding='utf-8-sig').strip(),'checkpoint_sha256':hashlib.sha256(checkpoint.read_bytes()).hexdigest(),'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'input':[1,3,80,80],'channel_order':'BGR','range':[0,255],'live_class_index':1,'crop_scale':2.7,'torch':torch.__version__,'onnx':onnx.__version__,'onnxruntime':ort.__version__,'fixtures':results}
(assets/'minifasnet_v2.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
(root/'evidence/minifasnet-export-parity-2026-10-28.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
print(json.dumps(metadata,indent=2))

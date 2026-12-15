"""Local FULL latest + immutable checkpoint layout. No Git/network or cadence decisions."""
from pipeline.paths import code_path, config_path, consumer_path, resource_path
import json,re,shutil
from pathlib import Path
from pipeline.stages.delivery.verify_delivery import PUBLIC_FILES, sha
PUBLISHER=resource_path('incremental', 'publisher_direct_20261101')
LATEST='GG_Data/agent_export/latest'
LAYOUT='versioned-and-full-latest-v1'
FILES=PUBLIC_FILES|{'delivery_manifest.json'}

def delivery_paths(checkpoint_id):
 if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}',checkpoint_id) or checkpoint_id.casefold()=='latest':raise ValueError('Invalid or reserved checkpoint id')
 return 'GG_Data/agent_export/'+checkpoint_id,LATEST

def check_tree(root,manifest_sha256=None):
 root=Path(root).resolve()
 if any(p.is_symlink() or not p.resolve().is_relative_to(root) for p in root.rglob('*')):raise ValueError('Unsafe delivery path')
 if {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}!=FILES:raise ValueError('Delivery tree differs from exact public allowlist')
 path=root/'delivery_manifest.json'
 if manifest_sha256 is not None and sha(path)!=manifest_sha256:raise ValueError('Layout manifest hash differs')
 manifest=json.loads(path.read_text(encoding='utf-8'))
 if manifest.get('schema')!='geoai-public-delivery-v1' or set(manifest['files'])!=PUBLIC_FILES:raise ValueError('Unsupported delivery tree')
 if manifest_sha256 is not None:
  for name,digest in manifest['files'].items():
   if sha(root/name)!=digest:raise ValueError('Layout public file hash differs: '+name)
 return manifest

def verify_full_layout(repo_root,*,checkpoint_id,manifest_sha256):
 root=Path(repo_root).resolve();version,latest=delivery_paths(checkpoint_id)
 for path in [root/version,root/latest]:
  if not path.resolve().is_relative_to(root) or path.is_symlink():raise ValueError('Delivery target leaves repository')
  if check_tree(path,manifest_sha256)['checkpoint_id']!=checkpoint_id:raise ValueError('Latest points to a different checkpoint')
 return dict(layout=LAYOUT,destination=version,latest_destination=latest,manifest_sha256=manifest_sha256)

def install_full_layout(repo_root,package_dir,*,manifest_sha256):
 root=Path(repo_root).resolve();package=Path(package_dir).resolve()
 if not root.is_relative_to(PUBLISHER) or root==package or root.is_relative_to(package) or package.is_relative_to(root):raise ValueError('Use a separate owned delivery repository')
 manifest=check_tree(package,manifest_sha256);version,latest=delivery_paths(manifest['checkpoint_id']);target=root/version;current=root/latest
 if not target.resolve().is_relative_to(root) or not current.resolve().is_relative_to(root) or target.is_symlink() or current.is_symlink():raise ValueError('Unsafe delivery target')
 if target.exists():raise ValueError('Immutable checkpoint already exists')
 if current.exists():check_tree(current)  # Do not delete unknown/old user content or materialize old LFS.
 target.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(package,target);shutil.copytree(package,current,dirs_exist_ok=True)
 return verify_full_layout(root,checkpoint_id=manifest['checkpoint_id'],manifest_sha256=manifest_sha256)

def verify_staged_paths(staged,*,checkpoint_id):
 version,latest=delivery_paths(checkpoint_id);required={version+'/'+name for name in FILES};allowed=required|{latest+'/'+name for name in FILES}
 if not required<=set(staged) or not set(staged)<=allowed or latest+'/delivery_manifest.json' not in staged:raise ValueError('Staged files differ from versioned and latest public allowlist')

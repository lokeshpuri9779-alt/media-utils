"""Persistent runtime state for Astra's durable control plane."""
from __future__ import annotations
import json, os, tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone

SCHEMA_VERSION=1
CHECKPOINT_TTL_SECONDS=7*24*60*60

def default_state() -> dict:
    return {
        "schema_version":SCHEMA_VERSION,
        "active_route":None,
        "canary_passes":{},
        "quarantined":{},
        "checkpoints":{},
        "dead_letter":{},
        "last_migration":None,
        "updated_at":None,
    }

def load(path: str | Path) -> dict:
    p=Path(path)
    if not p.exists():
        return default_state()
    try:
        data=json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError,OSError):
        # Corrupt state must never cause an unsafe route assumption.
        data=default_state()
        data["recovery"]="corrupt_state_fail_closed"
        return data
    if not isinstance(data,dict):
        clean=default_state()
        clean["recovery"]="non_object_state_fail_closed"
        return clean
    if data.get("schema_version") != SCHEMA_VERSION:
        clean=default_state()
        clean["recovery"]="unsupported_schema_fail_closed"
        return clean
    out={**default_state(),**data}
    for field in ("canary_passes","quarantined","checkpoints","dead_letter"):
        if not isinstance(out.get(field),dict):
            out[field]={}
            out["recovery"]="malformed_bucket_fail_closed"
    return out

def save(path: str | Path, state: dict) -> None:
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
    out={**default_state(),**state}
    out["schema_version"]=SCHEMA_VERSION
    out["updated_at"]=datetime.now(timezone.utc).isoformat()
    fd,tmp=tempfile.mkstemp(prefix=p.name+".",dir=str(p.parent))
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(out,f,indent=2,sort_keys=True)
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp,p)
        try:
            dir_fd=os.open(p.parent,os.O_RDONLY)
        except OSError:
            dir_fd=None
        if dir_fd is not None:
            try:
                os.fsync(dir_fd)
            except OSError:
                pass
            finally:
                os.close(dir_fd)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def quarantine(state: dict, key: str, reason: str) -> dict:
    out={**state,"quarantined":dict(state.get("quarantined",{}))}
    out["quarantined"][key]={"reason":reason,"at":datetime.now(timezone.utc).isoformat()}
    if out.get("active_route")==key: out["active_route"]=None
    return out

def record_canary(state: dict, key: str, passed: bool) -> dict:
    out={**state,"canary_passes":dict(state.get("canary_passes",{}))}
    out["canary_passes"][key]=out["canary_passes"].get(key,0)+1 if passed else 0
    return out

def checkpoint(state: dict, job_id: str, payload: dict, *, now=None,
               ttl_seconds=CHECKPOINT_TTL_SECONDS) -> dict:
    out={**state,"checkpoints":dict(state.get("checkpoints",{}))}
    now=now or datetime.now(timezone.utc)
    stamped=dict(payload)
    stamped.setdefault("checkpointed_at",now.isoformat())
    if ttl_seconds is not None:
        stamped.setdefault("expires_at",
                           (now+timedelta(seconds=ttl_seconds)).isoformat())
    out["checkpoints"][job_id]=stamped
    return out

def _parse_time(raw):
    try:
        return datetime.fromisoformat(str(raw).replace("Z","+00:00")) if raw else None
    except (ValueError,TypeError):
        return None

def expire_checkpoints(state: dict, *, now=None,
                       ttl_seconds=CHECKPOINT_TTL_SECONDS) -> tuple[dict,list]:
    """Dead-letter stale checkpoints; never silently resume or drop them.

    Returns (new_state, dead_lettered_job_ids). A checkpoint with no
    parseable timestamp cannot be proven fresh, so it is dead-lettered
    immediately (fail closed) with its record kept for manual review.
    """
    now=now or datetime.now(timezone.utc)
    out={**state,"checkpoints":dict(state.get("checkpoints",{})),
         "dead_letter":dict(state.get("dead_letter",{}))}
    routed=[]
    for job_id,payload in list(out["checkpoints"].items()):
        expires=None
        if isinstance(payload,dict):
            expires=_parse_time(payload.get("expires_at"))
            if expires is None:
                started=_parse_time(payload.get("checkpointed_at"))
                if started is not None and ttl_seconds is not None:
                    expires=started+timedelta(seconds=ttl_seconds)
        if expires is not None and now<expires:
            continue
        reason=("checkpoint_timestamp_missing_or_invalid" if expires is None
                else "checkpoint_ttl_expired")
        out["dead_letter"].setdefault(job_id,{
            "kind":"checkpoint","reason":reason,
            "dead_lettered_at":now.isoformat(),"auto_retry":False,
            "requires_manual_reconciliation":True,"record":payload})
        del out["checkpoints"][job_id]
        routed.append(job_id)
    return out,routed

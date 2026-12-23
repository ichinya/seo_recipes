"""Conservative local estimate; no requests or billing actions."""
from datetime import date
from decimal import Decimal
BOUNDARY = date(2026, 12, 22)

def cohort(created_on, verified, plus, grandfathered_allowance=None):
    if verified is not True or plus is not True or not isinstance(created_on,str):
        return "UNKNOWN"
    try:
        day = date.fromisoformat(created_on)
    except ValueError:
        return "UNKNOWN"
    if day >= BOUNDARY:
        return "NEW"
    if type(grandfathered_allowance) is int and grandfathered_allowance >= 0:
        return "LEGACY"
    return "UNKNOWN"

def estimate(*, created_on, verified, plus, agent_enabled, allowance, used, mode,
             tokens, provider_cost, auto_enabled, project_selected, severity, minimum="HIGH"):
    group = cohort(created_on,verified,plus,allowance)
    if mode not in {"AUTO","MANUAL","RERUN"}:
        return {"state":"UNKNOWN"}
    if plus is not True or agent_enabled is not True:
        return {"state":"PREREQUISITES_NOT_ESTABLISHED"}
    if group == "UNKNOWN":
        return {"state":"UNKNOWN_COHORT"}
    if mode=="AUTO":
        if auto_enabled is False or project_selected is False:
            return {"state":"AUTO_DISABLED_OR_EXCLUDED"}
        if auto_enabled is not True or project_selected is not True:
            return {"state":"UNKNOWN_ELIGIBILITY"}
        levels={"LOW":0,"MEDIUM":1,"HIGH":2,"CRITICAL":3}
        if group=="NEW":
            if severity not in levels or minimum not in levels:
                return {"state":"UNKNOWN_ELIGIBILITY"}
            if levels[severity]<levels[minimum]:
                return {"state":"AUTO_INELIGIBLE"}
        elif severity not in {"MEDIUM","HIGH"}:
            return {"state":"UNKNOWN_ELIGIBILITY"}
    if group == "LEGACY":
        if type(used) is not int or used<0:
            return {"state":"UNKNOWN_ALLOWANCE"}
        if used<allowance:
            return {"state":"INCLUDED","charge":Decimal(0)}
    if not isinstance(provider_cost,Decimal) or not provider_cost.is_finite() or provider_cost<0:
        return {"state":"UNKNOWN_COST"}
    if group=="NEW":
        if type(tokens) is not int or tokens<0:
            return {"state":"UNKNOWN_COST"}
        extra=Decimal(tokens)*Decimal("0.25")/Decimal(1000000)
    else:
        extra=Decimal("0.30")
    return {"state":"ESTIMATE","charge":provider_cost+extra}

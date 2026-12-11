"""Tomcat 9 (Ubuntu package tomcat9) web applications: deploy a .war that is on the server, undeploy it.

Tomcat's Host has autoDeploy=true (Ubuntu default): a NAME.war placed in /var/lib/tomcat9/webapps is unpacked to
webapps/NAME and served at /NAME/ (ROOT.war → /); removing NAME.war undeploys it and deletes the unpacked folder.
The background check runs every ~10 s, so verification waits for the folder and then asks Tomcat over HTTP.
"""
from __future__ import annotations

import re

from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import same_argv

WEBAPPS = "/var/lib/tomcat9/webapps"
APP_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
WAIT = 80                                     # retries × 0.5 s (+ the command time): autoDeploy runs every ~10 s


def _app(v, ctx):
    v = str(v).strip()
    if not APP_RE.match(v):
        raise V.ValidationError("app", "letters, digits, '_' and '-' (ROOT = the / application)")
    return v


def _war(v, ctx):
    v = V.abs_path(v, "war")
    try:
        ok = v.endswith(".war") and ctx.executor.stat(v)["type"] == "file"
    except OSError:
        ok = False
    if not ok:
        raise V.ValidationError("war", f"{v}: an existing .war file on the selected server")
    return v


def _installed(a, ctx):
    if not ctx.executor.exists(WEBAPPS):
        raise V.ValidationError("app", f"{WEBAPPS} not found: install the tomcat9 package first")


def url(app: str) -> str:
    return "http://127.0.0.1:8080/" + ("" if app == "ROOT" else f"{app}/")


def http_code(app: str, want_ok: bool) -> Check:
    def ok(r):
        code = r.stdout.strip()[-3:]
        return (code not in ("000", "404")) if want_ok else code == "404"
    return Check(T(f"Tomcat answers {url(app)} ({'not 404' if want_ok else '404'})", f"Tomcat 응답 {url(app)} ({'404 아님' if want_ok else '404'})"),
                 ["curl", "-s", "-o", "/dev/null", "-m", "5", "-w", "%{http_code}", url(app)], ok, retries=20)


def _deploy_guards(a, ctx):
    if ctx.executor.exists(f"{WEBAPPS}/{a['app']}") or ctx.executor.exists(f"{WEBAPPS}/{a['app']}.war"):
        return [Guard("confirm", T(f"{a['app']} is deployed: Tomcat redeploys it with the new file (sessions are lost).",
                                   f"{a['app']} 가 이미 배포되어 있어 새 파일로 다시 배포합니다 (세션이 끊깁니다)."))]
    return []


def _deploy_plan(a, ctx):
    _installed(a, ctx)
    return [Step(["install", "-o", "tomcat", "-g", "tomcat", "-m", "0644", "--", a["war"], f"{WEBAPPS}/{a['app']}.war"],
                 note=T("autoDeploy unpacks it within ~10 s", "autoDeploy 가 약 10초 안에 압축을 풉니다"))]


register(Action(
    id="tomcat.deploy", area="services", title=T("Deploy a web application (.war)", "웹 애플리케이션 배포 (.war)"), risk="medium",
    privileged=True, helper=True, commands=["install", "curl"],
    summary=T("Copies the .war into /var/lib/tomcat9/webapps as NAME.war; Tomcat (autoDeploy) unpacks it and serves /NAME/.",
              ".war 를 /var/lib/tomcat9/webapps 에 NAME.war 로 복사하면 Tomcat(autoDeploy)이 압축을 풀어 /NAME/ 으로 제공합니다."),
    params=[Param("war", required=True, validate=_war, label=T(".war file on the server", "서버의 .war 파일")),
            Param("app", required=True, validate=_app, label=T("Context name", "컨텍스트 이름"))],
    guards=_deploy_guards, plan=_deploy_plan, remote=same_argv(_deploy_plan),
    verify=lambda a, ctx: [
        # newer than the .war: on a redeploy the old folder exists already; Tomcat's folder is not readable by others
        Check(T(f"Unpacked to {WEBAPPS}/{a['app']}/WEB-INF after the copy", f"복사 후 {WEBAPPS}/{a['app']}/WEB-INF 로 압축 해제"),
              ["find", f"{WEBAPPS}/{a['app']}/WEB-INF", "-maxdepth", "0", "-newer", f"{WEBAPPS}/{a['app']}.war"],
              lambda r: r.returncode == 0 and bool(r.stdout.strip()), privileged=True, retries=WAIT),
        http_code(a["app"], True)],
    cli=lambda a: [f"sudo install -o tomcat -g tomcat -m 0644 {a['war']} {WEBAPPS}/{a['app']}.war", f"curl -I {url(a['app'])}"],
))


def _undeploy_guards(a, ctx):
    g = [Guard("confirm", T(f"{url(a['app'])} stops answering; Tomcat deletes {WEBAPPS}/{a['app']}/.",
                            f"{url(a['app'])} 가 응답하지 않게 되고 Tomcat 이 {WEBAPPS}/{a['app']}/ 를 삭제합니다."))]
    return g


def _undeploy_plan(a, ctx):
    if not ctx.executor.exists(f"{WEBAPPS}/{a['app']}.war"):
        raise V.ValidationError("app", f"{a['app']}.war is not in {WEBAPPS}: only .war deployments are undeployed here "
                                "(an unpacked folder without a .war is left alone)")
    return [Step(["rm", "-f", "--", f"{WEBAPPS}/{a['app']}.war"])]


register(Action(
    id="tomcat.undeploy", area="services", title=T("Undeploy a web application", "웹 애플리케이션 배포 해제"), risk="medium",
    privileged=True, helper=True, commands=["rm", "curl"],
    summary=T("Removes NAME.war; Tomcat undeploys the application and deletes its unpacked folder.",
              "NAME.war 를 지우면 Tomcat 이 애플리케이션을 내리고 압축 해제 폴더를 삭제합니다."),
    params=[Param("app", required=True, validate=_app)],
    guards=_undeploy_guards, plan=_undeploy_plan, remote=same_argv(_undeploy_plan),
    verify=lambda a, ctx: [
        Check(T(f"{WEBAPPS}/{a['app']} removed by Tomcat", f"Tomcat 이 {WEBAPPS}/{a['app']} 삭제"),
              ["test", "!", "-e", f"{WEBAPPS}/{a['app']}"], privileged=True, retries=WAIT),
        http_code(a["app"], False)],
))

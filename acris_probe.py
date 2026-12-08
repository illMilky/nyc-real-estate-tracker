"""One-time, low-volume check of the public ACRIS deed search form.

No document downloads, search submissions, personal names or persistent cookies.
Stop if access is denied or robots policy disallows the search.
"""
import json
from html.parser import HTMLParser
from urllib.parse import urlparse
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser

HOST="a836-acris.nyc.gov"
BASE="https://"+HOST
FORM=BASE+"/DS/DocumentSearch/DocumentType"
AGENT="NYC-Real-Estate-Tracker/1.0"
LIMIT=512*1024

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlparse(newurl).scheme!="https" or urlparse(newurl).hostname!=HOST:
            raise ValueError("Unexpected redirect; stopping")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(url):
    if urlparse(url).hostname!=HOST or urlparse(url).scheme!="https":
        raise ValueError("Unexpected host")
    req=Request(url,headers={"User-Agent":AGENT,"Accept":"text/html,text/plain"})
    with build_opener(SafeRedirect()).open(req,timeout=25) as response:
        data=response.read(LIMIT+1)
        if len(data)>LIMIT:
            raise ValueError("Response exceeds conservative limit")
        return data.decode("utf-8",errors="replace"),response.geturl()

class FormInfo(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms=[]
        self.form=None
        self.select=None
        self.option=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="form":
            self.form={"method":a.get("method","get"),"action":a.get("action",""),"fields":[]}
            self.forms.append(self.form)
        elif self.form is not None and tag in ("input","select","textarea"):
            field={"name":a.get("name",""),"type":a.get("type",tag)}
            self.form["fields"].append(field)
            if tag=="select":
                self.select=field
                field["options"]=[]
        elif tag=="option" and self.select is not None:
            self.option={"value":a.get("value",""),"label":""}
            self.select["options"].append(self.option)
    def handle_data(self,data):
        if self.option is not None:
            self.option["label"]+=data.strip()
    def handle_endtag(self,tag):
        if tag=="option":self.option=None
        elif tag=="select":self.option=None;self.select=None
        elif tag=="form":self.form=None;self.select=None;self.option=None

def main():
    try:
        robots,_=fetch(BASE+"/robots.txt")
    except HTTPError as exc:
        # Missing policy is not permission; stop for manual review rather than guessing.
        raise RuntimeError(f"Robots policy unavailable (HTTP {exc.code}); no form requests made") from exc
    if "<html" in robots.lower() or not any(line.lower().lstrip().startswith("user-agent:") for line in robots.splitlines()):
        raise ValueError("Robots response is not a recognizable policy; stopping")
    policy=RobotFileParser()
    policy.parse(robots.splitlines())
    if not policy.can_fetch(AGENT,FORM):
        raise ValueError("Robots policy disallows form access")
    print("Robots policy permits form inspection only; not evidence of permission for recurring scraping.")
    html,url=fetch(FORM)
    if any(word in html.lower() for word in ("verify you are human","access denied","captcha","request blocked")):
        raise ValueError("Access challenge or restriction encountered; stopping")
    parser=FormInfo()
    parser.feed(html)
    if not parser.forms or not any(f["fields"] for f in parser.forms):
        raise ValueError("No usable search form returned")
    # Field names and public option labels only; do not log hidden values or cookies.
    print("Form URL:",url)
    print(json.dumps(parser.forms,indent=2))
    print("Inspection complete. No searches submitted or monitoring enabled.")

if __name__=="__main__":
    main()

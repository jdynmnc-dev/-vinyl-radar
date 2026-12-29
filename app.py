
import os, re, json, sqlite3, threading, time, smtplib, base64, binascii, secrets
from email.message import EmailMessage
from datetime import datetime, timezone
from contextlib import contextmanager
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl, Field
from dotenv import load_dotenv

load_dotenv()
DB=os.getenv("DATABASE_PATH","vinyl_radar.sqlite3")
INTERVAL=max(15,int(os.getenv("CHECK_INTERVAL_MINUTES","360")))*60
app=FastAPI(title="Vinyl Radar",version="1.1.0")

@app.middleware("http")
async def require_login(request, call_next):
    # Keep the health endpoint available to Render while protecting the app and API.
    if request.url.path == "/health":
        return await call_next(request)
    expected_user=os.getenv("APP_USERNAME", "")
    expected_password=os.getenv("APP_PASSWORD", "")
    if not expected_user or not expected_password:
        return PlainTextResponse("Vinyl Radar login is not configured. Set APP_USERNAME and APP_PASSWORD in the hosting environment.", status_code=503)
    auth=request.headers.get("authorization", "")
    try:
        scheme, token=auth.split(" ", 1)
        if scheme.lower() != "basic": raise ValueError("Unsupported authentication scheme")
        decoded=base64.b64decode(token, validate=True).decode("utf-8")
        username, separator, password=decoded.partition(":")
        valid=bool(separator) and secrets.compare_digest(username, expected_user) and secrets.compare_digest(password, expected_password)
    except (ValueError, UnicodeDecodeError, binascii.Error):
        valid=False
    if not valid:
        return PlainTextResponse("Authentication required", status_code=401, headers={"WWW-Authenticate": 'Basic realm="Vinyl Radar"'})
    return await call_next(request)

@app.get("/health")
def health():
    return {"status":"ok"}

@contextmanager
def db():
    c=sqlite3.connect(DB)
    c.row_factory=sqlite3.Row
    try:
        yield c
        c.commit()
    finally: c.close()

def init():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS editions(id INTEGER PRIMARY KEY, artist TEXT NOT NULL, title TEXT NOT NULL, edition TEXT DEFAULT '', target REAL, catalogue TEXT DEFAULT '', image TEXT DEFAULT '', created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS offers(id INTEGER PRIMARY KEY, edition_id INTEGER NOT NULL, retailer TEXT NOT NULL, url TEXT NOT NULL, uk_shipping INTEGER DEFAULT 0, shipping_note TEXT DEFAULT '', last_price REAL, currency TEXT DEFAULT 'GBP', availability TEXT DEFAULT 'unknown', last_checked TEXT, last_error TEXT DEFAULT '', FOREIGN KEY(edition_id) REFERENCES editions(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS price_history(id INTEGER PRIMARY KEY, offer_id INTEGER NOT NULL, price REAL NOT NULL, currency TEXT NOT NULL, checked_at TEXT NOT NULL, FOREIGN KEY(offer_id) REFERENCES offers(id) ON DELETE CASCADE);
        """)
init()

class EditionIn(BaseModel):
    artist:str=Field(min_length=1,max_length=160)
    title:str=Field(min_length=1,max_length=200)
    edition:str=""
    target:float|None=None
    catalogue:str=""
    image:str=""
class OfferIn(BaseModel):
    retailer:str=Field(min_length=1,max_length=120)
    url:HttpUrl
    uk_shipping:bool=False
    shipping_note:str=""
class CheckIn(BaseModel):
    offer_id:int

def now(): return datetime.now(timezone.utc).isoformat()

def get_jsonld_product(soup):
    def walk(obj):
        if isinstance(obj,dict):
            typ=obj.get("@type",[])
            if isinstance(typ,str): typ=[typ]
            if any(t.lower()=="product" for t in typ): return obj
            for v in obj.values():
                found=walk(v)
                if found:return found
        elif isinstance(obj,list):
            for v in obj:
                found=walk(v)
                if found:return found
        return None
    for tag in soup.find_all("script",type="application/ld+json"):
        try:
            found=walk(json.loads(tag.string or tag.get_text()))
            if found:return found
        except Exception: pass
    return {}

def extract_price(url):
    host=urlparse(url).netloc.lower().split(":",1)[0]
    if not host: raise ValueError("Invalid product URL")
    # Do not scrape marketplaces whose terms or API access rules require an authorised integration.
    if host == "vinted.co.uk" or host.endswith(".vinted.co.uk"):
        raise ValueError("Vinted automated checks are disabled. Open the saved listing and review its price manually; automated scraping is not authorised by Vinted's UK terms.")
    if host == "ebay.co.uk" or host.endswith(".ebay.co.uk") or host == "amazon.co.uk" or host.endswith(".amazon.co.uk"):
        raise ValueError("Official marketplace API access is not configured. Open the saved listing and review its price manually until API access is approved and connected.")
    headers={"User-Agent":"Mozilla/5.0 (compatible; VinylRadar/1.0; +personal price tracker)"}
    r=requests.get(url,headers=headers,timeout=18)
    r.raise_for_status()
    soup=BeautifulSoup(r.text,"html.parser")
    product=get_jsonld_product(soup)
    offers=product.get("offers",{})
    if isinstance(offers,list): offers=offers[0] if offers else {}
    price=offers.get("price") or offers.get("lowPrice")
    currency=offers.get("priceCurrency") or "GBP"
    if not price:
        for key in ['product:price:amount','og:price:amount']:
            tag=soup.find("meta",property=key) or soup.find("meta",attrs={"name":key})
            if tag and tag.get("content"): price=tag["content"]; break
    if not price:
        text=soup.get_text(" ",strip=True)
        m=re.search(r"(?:£|GBP\s*)(\d{1,4}(?:[.,]\d{2})?)",text)
        if m: price=m.group(1).replace(",",".")
    if price is None: raise ValueError("No reliable price found on this page")
    try: price=float(str(price).replace(",",""))
    except Exception: raise ValueError("Could not interpret the product price")
    availability=str(offers.get("availability","unknown")).lower()
    if "instock" in availability: availability="in stock"
    elif "outofstock" in availability or "soldout" in availability: availability="out of stock"
    elif "preorder" in availability: availability="preorder"
    else: availability="unknown"
    return round(price,2),currency,availability

def send_alert(artist,title,edition,retailer,price,target,url):
    host=os.getenv("SMTP_HOST"); to=os.getenv("USER_EMAIL")
    if not (host and to and os.getenv("SMTP_USERNAME") and os.getenv("SMTP_PASSWORD") and os.getenv("SMTP_FROM")): return
    msg=EmailMessage()
    msg["Subject"]=f"Vinyl Radar price alert: {artist} — {title}"
    msg["From"]=os.getenv("SMTP_FROM"); msg["To"]=to
    msg.set_content(f"{artist} — {title} ({edition or 'edition not specified'}) is now £{price:.2f} at {retailer}, at or below your £{target:.2f} target.\\n\\n{url}")
    with smtplib.SMTP(host,int(os.getenv("SMTP_PORT","587"))) as s:
        s.starttls(); s.login(os.getenv("SMTP_USERNAME"),os.getenv("SMTP_PASSWORD")); s.send_message(msg)

def check_offer(offer_id):
    with db() as c:
        row=c.execute("""SELECT o.*,e.artist,e.title,e.edition,e.target FROM offers o JOIN editions e ON e.id=o.edition_id WHERE o.id=?""",(offer_id,)).fetchone()
        if not row: return
        try:
            price,currency,availability=extract_price(row["url"])
            c.execute("UPDATE offers SET last_price=?,currency=?,availability=?,last_checked=?,last_error='' WHERE id=?",(price,currency,availability,now(),offer_id))
            c.execute("INSERT INTO price_history(offer_id,price,currency,checked_at) VALUES(?,?,?,?)",(offer_id,price,currency,now()))
            if row["target"] is not None and currency=="GBP" and price<=row["target"] and row["uk_shipping"]:
                # Alert only on a new crossing or a new lower price, avoiding repeat mail on every poll.
                prev=c.execute("SELECT price FROM price_history WHERE offer_id=? ORDER BY id DESC LIMIT 2",(offer_id,)).fetchall()
                if len(prev)==1 or (len(prev)>1 and prev[1]["price"]>row["target"]):
                    try: send_alert(row["artist"],row["title"],row["edition"],row["retailer"],price,row["target"],row["url"])
                    except Exception as e: c.execute("UPDATE offers SET last_error=? WHERE id=?",("Email alert failed: "+str(e)[:180],offer_id))
        except Exception as e:
            c.execute("UPDATE offers SET last_checked=?,last_error=? WHERE id=?",(now(),str(e)[:240],offer_id))

def scheduler():
    while True:
        try:
            with db() as c: ids=[r["id"] for r in c.execute("SELECT id FROM offers")]
            for oid in ids: check_offer(oid); time.sleep(2)
        except Exception: pass
        time.sleep(INTERVAL)

@app.on_event("startup")
def start_scheduler():
    threading.Thread(target=scheduler,daemon=True).start()

@app.get("/",response_class=HTMLResponse)
def home():
    with open("index.html",encoding="utf-8") as f:return f.read()

@app.get("/api/editions")
def list_editions():
    with db() as c:
        editions=[dict(r) for r in c.execute("SELECT * FROM editions ORDER BY id DESC")]
        for e in editions:
            e["offers"]=[dict(r) for r in c.execute("SELECT * FROM offers WHERE edition_id=? ORDER BY id",(e["id"],))]
            for o in e["offers"]:
                o["history"]=[dict(h) for h in c.execute("SELECT price,currency,checked_at FROM price_history WHERE offer_id=? ORDER BY id DESC LIMIT 12",(o["id"],))]
        return editions

@app.post("/api/editions")
def add_edition(data:EditionIn):
    with db() as c:
        cur=c.execute("INSERT INTO editions(artist,title,edition,target,catalogue,image,created) VALUES(?,?,?,?,?,?,?)",(data.artist,data.title,data.edition,data.target,data.catalogue,data.image,now()))
        return {"id":cur.lastrowid}

@app.put("/api/editions/{eid}")
def edit_edition(eid:int,data:EditionIn):
    with db() as c:
        cur=c.execute("UPDATE editions SET artist=?,title=?,edition=?,target=?,catalogue=?,image=? WHERE id=?",(data.artist,data.title,data.edition,data.target,data.catalogue,data.image,eid))
        if not cur.rowcount: raise HTTPException(404,"Edition not found")
        return {"ok":True}

@app.delete("/api/editions/{eid}")
def delete_edition(eid:int):
    with db() as c:
        c.execute("DELETE FROM price_history WHERE offer_id IN (SELECT id FROM offers WHERE edition_id=?)",(eid,))
        c.execute("DELETE FROM offers WHERE edition_id=?",(eid,))
        c.execute("DELETE FROM editions WHERE id=?",(eid,))
    return {"ok":True}

@app.post("/api/editions/{eid}/offers")
def add_offer(eid:int,data:OfferIn):
    with db() as c:
        if not c.execute("SELECT id FROM editions WHERE id=?",(eid,)).fetchone(): raise HTTPException(404,"Edition not found")
        cur=c.execute("INSERT INTO offers(edition_id,retailer,url,uk_shipping,shipping_note) VALUES(?,?,?,?,?)",(eid,data.retailer,str(data.url),int(data.uk_shipping),data.shipping_note))
        oid=cur.lastrowid
    threading.Thread(target=check_offer,args=(oid,),daemon=True).start()
    return {"id":oid}

@app.delete("/api/offers/{oid}")
def delete_offer(oid:int):
    with db() as c:
        c.execute("DELETE FROM price_history WHERE offer_id=?",(oid,))
        c.execute("DELETE FROM offers WHERE id=?",(oid,))
    return {"ok":True}

@app.post("/api/offers/{oid}/check")
def manual_check(oid:int):
    check_offer(oid)
    with db() as c:
        r=c.execute("SELECT * FROM offers WHERE id=?",(oid,)).fetchone()
        if not r: raise HTTPException(404,"Offer not found")
        return dict(r)

@app.get("/api/export")
def export():
    return JSONResponse(list_editions())

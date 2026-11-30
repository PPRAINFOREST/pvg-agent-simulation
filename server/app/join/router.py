"""轻量加入网页与二维码路由。"""
import io

import qrcode
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from app.join.page import build_html

router = APIRouter()


@router.get("/join", response_class=HTMLResponse)
async def join_page():
    return build_html()


@router.get("/join/qr.png")
async def join_qr(request: Request):
    host = request.headers.get("host", "localhost:8000")
    url = f"http://{host}/join"
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return Response(content=buf.getvalue(), media_type="image/png")

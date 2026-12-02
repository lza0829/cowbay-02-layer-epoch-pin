# -*- coding: utf-8 -*-
"""层叠世代钉 HTTP 路由：升代路由 / 见证表 / 层叠摘要列贯通。"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from urllib.parse import quote

from app.db import 连接, 预置目录
from app.modules import 层叠世代钉 as 钉

api = APIRouter(prefix="/层叠世代", tags=["层叠世代钉"])


def _拒绝(e: 钉.层见拒绝) -> HTTPException:
    return HTTPException(status_code=400, detail={"错码": e.错码, "错误": str(e)})


class 升代体(BaseModel):
    卷号: str = "卷甲"
    目标代: int | None = None


class 开打体(BaseModel):
    卷号: str = "卷甲"
    快照号: str | None = None
    见证号: str | None = None


class 飞写体(BaseModel):
    快照号: str
    世代字串: str = ""
    见证号: str = ""


class 快照号体(BaseModel):
    快照号: str


class 夹具体(BaseModel):
    夹具: str = "cow_epoch_frozen"


@api.get("/状态")
def 状态():
    c = 连接()
    try:
        钉.初始化(c)
        return 钉.状态(c)
    finally:
        c.close()


@api.get("/核证")
def 核证(快照号: str | None = None):
    c = 连接()
    try:
        钉.初始化(c)
        return 钉.核证(c, 快照号)
    finally:
        c.close()


@api.get("/样张")
def 样张(快照号: str, 下载: int = 0):
    c = 连接()
    try:
        钉.初始化(c)
        try:
            s = 钉.样张(c, 快照号)
        except 钉.层见拒绝 as e:
            raise HTTPException(
                status_code=404 if e.错码 == "快照不存在" else 400,
                detail={"错码": e.错码, "错误": str(e)},
            ) from e
        if 下载:
            文件名 = quote(f"{快照号}.hex")
            return PlainTextResponse(
                s["hex"],
                media_type="text/plain; charset=utf-8",
                headers={
                    "Content-Disposition":
                        f"attachment; filename=sample.hex; filename*=UTF-8''{文件名}",
                },
            )
        return s
    finally:
        c.close()


@api.post("/升代")
def 升代(body: 升代体):
    c = 连接()
    try:
        钉.初始化(c)
        try:
            return 钉.升代(c, 卷号=body.卷号, 目标代=body.目标代)
        except 钉.层见拒绝 as e:
            raise _拒绝(e) from e
    finally:
        c.close()


@api.post("/飞行开打")
def 飞行开打(body: 开打体):
    c = 连接()
    try:
        钉.初始化(c)
        try:
            return 钉.飞行开打(
                c, 卷号=body.卷号, 快照号=body.快照号, 见证号=body.见证号
            )
        except 钉.层见拒绝 as e:
            raise _拒绝(e) from e
    finally:
        c.close()


@api.post("/飞行写")
def 飞行写(body: 飞写体):
    c = 连接()
    try:
        钉.初始化(c)
        try:
            return 钉.飞行写(
                c, 快照号=body.快照号, 世代字串=body.世代字串, 见证号=body.见证号
            )
        except 钉.层见拒绝 as e:
            raise _拒绝(e) from e
    finally:
        c.close()


@api.post("/抽见证")
def 抽见证(body: 快照号体):
    c = 连接()
    try:
        钉.初始化(c)
        try:
            return 钉.抽见证(c, 快照号=body.快照号)
        except 钉.层见拒绝 as e:
            raise _拒绝(e) from e
    finally:
        c.close()


@api.post("/拉起恢复")
def 拉起恢复():
    c = 连接()
    try:
        钉.初始化(c)
        return 钉.拉起恢复(c)
    finally:
        c.close()


@api.post("/载入夹具")
def 载入夹具(body: 夹具体):
    """执行完整可执行夹具（含升代/对撞/断言），返回夹具报告。"""
    c = 连接()
    try:
        钉.初始化(c)
        try:
            path = 钉._夹具路径(body.夹具, 预置目录)
            return {"报告": 钉.跑夹具文件(c, path)}
        except 钉.层见拒绝 as e:
            raise _拒绝(e) from e
        except FileNotFoundError as e:
            raise HTTPException(404, detail={"错码": "夹具不存在", "错误": str(e)}) from e
    finally:
        c.close()


@api.post("/载入启动种子")
def 载入启动种子(body: 夹具体):
    """只载入启动态：卷水位 3 + F-飞层 飞行持见证（升代前）。"""
    c = 连接()
    try:
        钉.初始化(c)
        try:
            return 钉.载入启动种子(c, body.夹具, 预置目录)
        except 钉.层见拒绝 as e:
            raise _拒绝(e) from e
        except FileNotFoundError as e:
            raise HTTPException(404, detail={"错码": "夹具不存在", "错误": str(e)}) from e
    finally:
        c.close()

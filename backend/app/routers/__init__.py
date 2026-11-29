"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

注：pipeline、errata 路由在 main.py 中提前注册，以确保固定路径不被
/api/{module}/{entry_id} 动态路由抢先匹配。
"""
from __future__ import annotations

from app.routers import resource

ROUTERS = [resource]

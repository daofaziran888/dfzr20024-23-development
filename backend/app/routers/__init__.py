"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import cross_module, resource, review_sheet

# review_sheet 的固定路径须先于 resource 的 /{module} 动态路径注册。
ROUTERS = [cross_module, review_sheet, resource]

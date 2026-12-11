"""
Web界面路由

处理前端页面渲染和聊天功能
"""
from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from config.time_config import time_config
from services.service_catalog import all_services
from api.chat_handler import (
    ProcessUserInput_stream,
    get_chat_session_registry,
    route_user_message,
)
from api.auth_dependencies import (
    AuthenticatedPrincipal,
    enforce_csrf,
    get_request_principal,
    resolve_request_identity,
)
import logging

# 创建logger实例
logger = logging.getLogger(__name__)
# 模板配置
templates = Jinja2Templates(directory="web/templates")

# Web路由器
router = APIRouter(tags=["Web界面"])

class ChatRequest(BaseModel):
    message: str
    state: str | None = None
    session_id: str | None = None
    owner_id: str | None = None
    route: str | None = None


class ChatResetRequest(BaseModel):
    session_id: str | None = None


class ChatRouteRequest(BaseModel):
    message: str
    session_id: str | None = None
    owner_id: str | None = None

@router.get("/", response_class=HTMLResponse, summary="主页")
async def read_root(request: Request):
    """渲染主页聊天界面"""
    from config.auth_config import AuthConfig

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "csrf_cookie_name": AuthConfig.from_env().csrf_cookie_name,
            "services": all_services(),
            "hours": time_config.get_business_hours(),
        },
    )


@router.get("/status", response_class=HTMLResponse, summary="系统状态页面")
async def system_status_page(request: Request):
    from api.health import build_health_status
    from config.time_config import time_config

    return templates.TemplateResponse(
        request=request,
        name="system_status.html",
        context={
            "status": build_health_status(request),
            "updated_at": time_config.current_datetime_str(),
            "version": "1.0.0",
        },
    )

@router.post("/chat/stream", summary="流式聊天")
async def chat_stream_endpoint(
    chat: ChatRequest,
    request: Request,
    principal: AuthenticatedPrincipal | None = Depends(get_request_principal),
):
    """处理流式聊天请求"""
    identity = resolve_request_identity(
        principal,
        chat.owner_id,
        legacy_fallback=chat.session_id,
    )
    enforce_csrf(request, principal)

    async def token_generator():
        async for token in ProcessUserInput_stream(
            chat.message,
            session_id=chat.session_id,
            owner_id=identity.owner_id,
            owner_authenticated=identity.authenticated,
            route=chat.route,
        ):
            yield token
    return StreamingResponse(token_generator(), media_type="text/plain")

@router.post("/chat", summary="聊天接口")
async def chat_endpoint(
    chat: ChatRequest,
    request: Request,
    principal: AuthenticatedPrincipal | None = Depends(get_request_principal),
):
    """非流式路径入口，页面默认使用/chat/stream"""
    identity = resolve_request_identity(
        principal,
        chat.owner_id,
        legacy_fallback=chat.session_id,
    )
    enforce_csrf(request, principal)

    async def token_generator():
        async for token in ProcessUserInput_stream(
            chat.message,
            session_id=chat.session_id,
            owner_id=identity.owner_id,
            owner_authenticated=identity.authenticated,
            route=chat.route,
        ):
            yield token
    return StreamingResponse(token_generator(), media_type="text/plain")


@router.post("/api/chat/route", include_in_schema=False)
async def route_chat_message(
    payload: ChatRouteRequest,
    principal: AuthenticatedPrincipal | None = Depends(get_request_principal),
):
    """Select the page endpoint without executing a task or mutating session state."""
    resolve_request_identity(
        principal,
        payload.owner_id,
        legacy_fallback=payload.session_id,
    )
    registry = get_chat_session_registry()
    session = registry.get_existing(payload.session_id) if payload.session_id else None
    return {"route": route_user_message(payload.message, session)}


@router.post("/api/chat/reset", include_in_schema=False)
async def reset_chat_session(
    payload: ChatResetRequest,
    request: Request,
    principal: AuthenticatedPrincipal | None = Depends(get_request_principal),
):
    enforce_csrf(request, principal)
    new_session_id = get_chat_session_registry().reset(payload.session_id)
    return {"status": "reset", "session_id": new_session_id}

@router.get("/user_behavior", response_class=HTMLResponse, summary="用户行为分析页面")
async def user_behavior_page(request: Request):
    """用户行为分析页面"""
    from config.auth_config import AuthConfig

    return templates.TemplateResponse(
        request=request,
        name="user_behavior_analysis.html",
        context={"csrf_cookie_name": AuthConfig.from_env().csrf_cookie_name},
    )

@router.get("/knowledge", response_class=HTMLResponse, summary="知识服务状态页面")
async def knowledge_page(request: Request):
    """MCP RAG 知识服务状态页面"""
    from config.auth_config import AuthConfig

    csrf_cookie_name = AuthConfig.from_env().csrf_cookie_name
    try:
        from api.knowledge import get_knowledge_status

        knowledge_data = await get_knowledge_status()
        return templates.TemplateResponse(
            request=request,
            name="knowledge_management.html",
            context={
                "knowledge_status": knowledge_data,
                "csrf_cookie_name": csrf_cookie_name,
            },
        )
    except Exception as e:
        return templates.TemplateResponse(
            request=request,
            name="knowledge_management.html",
            context={
                "knowledge_status": None,
                "error": str(e),
                "csrf_cookie_name": csrf_cookie_name,
            },
        )

@router.get("/stylists", response_class=HTMLResponse, summary="发型师状态页面")
async def stylist_page(request: Request):
    """发型师状态页面"""
    # 通过API层获取发型师数据
    try:
        from api.stylist import get_all_stylists
        
        # 调用API层函数获取数据
        stylists = await get_all_stylists()
        
        return templates.TemplateResponse(
            request=request,
            name="stylist.html",
            context={
                "stylists": stylists,
            },
        )
    except Exception as e:
        return templates.TemplateResponse(
            request=request,
            name="stylist.html",
            context={
                "stylists": [],
                "error": str(e),
            },
        )

@router.get("/stylist-schedule", response_class=HTMLResponse, summary="发型师排班页面")
async def stylist_schedule_page(
    request: Request,
    selected_date: date | None = Query(default=None, alias="date"),
):
    """发型师排班页面"""
    today = time_config.today().date()
    target_date = selected_date or today
    context = {
        "selected_date": target_date.isoformat(),
        "previous_date": date.fromordinal(max(1, target_date.toordinal() - 1)).isoformat(),
        "next_date": date.fromordinal(min(date.max.toordinal(), target_date.toordinal() + 1)).isoformat(),
        "today": today.isoformat(),
        "hours": time_config.get_business_hours(),
    }
    try:
        from api.stylist import build_stylist_schedules
        schedules_data = build_stylist_schedules(target_date)
        schedule = [
            {
                "id": item.stylist_id,
                "name": item.stylist_name,
                "busy_periods": [period.model_dump() for period in item.busy_periods],
            }
            for item in schedules_data.stylists
        ]
        
        context["schedule"] = schedule
    except Exception:
        logger.exception("加载发型师排班数据失败")
        context.update(schedule=[], error="排班暂时无法读取，请刷新重试。")
    return templates.TemplateResponse(request=request, name="stylist_schedule.html", context=context)


@router.get("/user_behavior_analysis", response_class=HTMLResponse, summary="用户行为分析页面")
async def user_behavior_analysis_page(request: Request):
    """用户行为分析页面"""
    from config.auth_config import AuthConfig

    return templates.TemplateResponse(
        request=request,
        name="user_behavior_analysis.html",
        context={"csrf_cookie_name": AuthConfig.from_env().csrf_cookie_name},
    )

@router.get("/admin", response_class=HTMLResponse, summary="系统管理页面")
async def admin_dashboard():
    return RedirectResponse("/status", status_code=307)


@router.get("/admin/database", response_class=HTMLResponse, summary="数据库状态页面")
async def database_admin_page():
    return RedirectResponse("/status#database", status_code=307)

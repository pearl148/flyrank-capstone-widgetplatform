import re
from pathlib import Path

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlmodel import Session

import services
from database import get_session
from errors import NotFound
from models import WidgetType

router = APIRouter(tags=["public"])
STATIC_DIR = Path(__file__).parent / "static"


class WidgetConfig(BaseModel):
    # Only what a stranger's browser needs to render the widget.
    public_id: str
    type: WidgetType
    title: str
    description: str
    fields: dict
    button_text: str
    display_options: dict
    version: int


@router.get("/widgets/{public_id}/config", response_model=WidgetConfig)
def get_widget_config(public_id: str, response: Response, session: Session = Depends(get_session)):
    widget = services.get_public_widget(session, public_id)
    response.headers["Cache-Control"] = "public, max-age=60"  # short: owners edit widgets
    return WidgetConfig(
        public_id=widget.public_id,
        type=widget.type,
        title=widget.title,
        description=widget.description,
        fields=widget.fields,
        button_text=widget.button_text,
        display_options=widget.display_options,
        version=widget.version,
    )


@router.get("/widget.{version}.js")
def widget_script(version: str):
    # `version` comes from the URL: only v1, v2, v3... may reach the filesystem.
    if not re.fullmatch(r"v\d+", version):
        raise NotFound("Not found")
    path = STATIC_DIR / f"widget.{version}.js"
    if not path.is_file():
        raise NotFound("Not found")
    return FileResponse(
        path,
        media_type="application/javascript",
        # safe to cache for a year: a new release gets a new URL
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )
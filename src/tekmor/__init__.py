"""Tekmor builds menus people can find things in, and opens them at the right place."""

from tekmor.api import Menu, context, fit
from tekmor.changes import Filed
from tekmor.draft import Diff, Draft
from tekmor.effort import EffortModel
from tekmor.embedders import Embedder, RememberingEmbedder, sentence_embedder, small_embedder
from tekmor.errors import (
    CatalogError,
    ContextFullError,
    GarbledReplyError,
    ModelError,
    RefusalError,
    SavedMenuError,
    TekmorError,
    TooLongError,
)
from tekmor.health import Health
from tekmor.items import Entry, Item
from tekmor.layout import Layout, Screen, Search
from tekmor.menu import Category
from tekmor.models import (
    CachedModel,
    ClaudeModel,
    LanguageModel,
    ServerModel,
)
from tekmor.recommend import Start
from tekmor.view import View
from tekmor.visits import Visit

__version__ = "0.1.0"
__all__ = [
    "CachedModel",
    "CatalogError",
    "Category",
    "ClaudeModel",
    "ContextFullError",
    "Diff",
    "Draft",
    "EffortModel",
    "Embedder",
    "Entry",
    "Filed",
    "GarbledReplyError",
    "Health",
    "Item",
    "LanguageModel",
    "Layout",
    "Menu",
    "ModelError",
    "RefusalError",
    "RememberingEmbedder",
    "SavedMenuError",
    "Screen",
    "Search",
    "ServerModel",
    "Start",
    "TekmorError",
    "TooLongError",
    "View",
    "Visit",
    "context",
    "fit",
    "sentence_embedder",
    "small_embedder",
]

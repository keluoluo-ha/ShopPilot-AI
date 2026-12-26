"""Model package: import all models so Alembic autogenerate sees them."""

from database.models.base import Base
from database.models.ecommerce import (
    Inventory,
    Order,
    OrderItem,
    Product,
    ProductSku,
    Return,
)
from database.models.identity import (
    Role,
    Shop,
    ShopAuthorization,
    Tenant,
    TenantMember,
    User,
)
from database.models.integration import (
    ApiIntegration,
    ApiUsageLog,
    AuditLog,
    OutboxEvent,
    SyncJob,
    WebhookEvent,
)
from database.models.knowledge import KnowledgeChunk, KnowledgeDocument
from database.models.metrics import DailyProductMetrics, DailyShopMetrics
from database.models.reports import InsightReport, NotificationDelivery
from database.models.workflow import (
    AgentRunRecord,
    EvaluationRecord,
    ToolCallRecordDB,
    WorkflowEvent,
    WorkflowRun,
)

__all__ = [
    "Base",
    "Tenant",
    "User",
    "Role",
    "TenantMember",
    "Shop",
    "ShopAuthorization",
    "Product",
    "ProductSku",
    "Order",
    "OrderItem",
    "Inventory",
    "Return",
    "ApiIntegration",
    "WebhookEvent",
    "SyncJob",
    "AuditLog",
    "ApiUsageLog",
    "OutboxEvent",
    "DailyShopMetrics",
    "DailyProductMetrics",
    "InsightReport",
    "NotificationDelivery",
    "KnowledgeDocument",
    "KnowledgeChunk",
    "WorkflowRun",
    "WorkflowEvent",
    "AgentRunRecord",
    "ToolCallRecordDB",
    "EvaluationRecord",
]

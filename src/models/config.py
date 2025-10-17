"""Simplified data models for CPQ Agent"""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


class CustomerInfo(BaseModel):
    """Customer information"""
    name: str
    company: str


class PumpRequirements(BaseModel):
    """Pump requirements from customer"""
    gpm: Optional[float] = None
    head_ft: Optional[float] = None
    fluid: Optional[str] = None
    power: Optional[str] = None  # "230V_1ph" or "460V_3ph"
    environment: Optional[str] = None  # "ATEX" or "non-ATEX"
    maintenance_preference: Optional[str] = None  # "budget" or "low maintenance"
    
    def is_complete(self) -> bool:
        """Check if all required fields are filled"""
        return all([
            self.gpm is not None,
            self.head_ft is not None,
            self.fluid is not None,
            self.power is not None,
            self.environment is not None
        ])
    
    def get_missing_fields(self) -> List[str]:
        """Return list of missing required fields"""
        missing = []
        if self.gpm is None:
            missing.append("flow rate (GPM)")
        if self.head_ft is None:
            missing.append("head (feet)")
        if self.fluid is None:
            missing.append("fluid type")
        if self.power is None:
            missing.append("power available")
        if self.environment is None:
            missing.append("environment (ATEX or non-ATEX)")
        return missing


class PumpConfiguration(BaseModel):
    """Selected pump configuration"""
    family: str
    motor_hp: float
    voltage: str
    seal_type: str
    material: str
    mount: str
    impeller: str
    atex: bool = False


class BOMLineItem(BaseModel):
    """Bill of Materials line item"""
    sku: str
    desc: str
    qty: int
    unit_price: float
    ext_price: float


class Pricing(BaseModel):
    """Pricing information"""
    list_total: float
    discount_pct: float
    discount_amount: float
    net_total: float


class CPQCanvas(BaseModel):
    """Complete quote document"""
    customer: CustomerInfo
    requirements: PumpRequirements
    configuration: PumpConfiguration
    rationale: str
    bom: List[BOMLineItem]
    pricing: Pricing
    open_questions: List[str] = Field(default_factory=list)
    next_steps: List[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.now)


class QuoteState(BaseModel):
    """Overall workflow state"""
    customer_name: str = "Customer"
    company_name: str = "Company"
    requirements: PumpRequirements = Field(default_factory=PumpRequirements)
    configuration: Optional[PumpConfiguration] = None
    bom: List[Dict[str, Any]] = Field(default_factory=list)
    pricing: Optional[Dict[str, Any]] = None
    canvas: Optional[CPQCanvas] = None
    canvas_path: Optional[str] = None
    conversation_history: List[Dict[str, str]] = Field(default_factory=list)
    quote_requested: bool = False
    
    def add_message(self, role: str, content: str):
        """Add message to conversation history"""
        self.conversation_history.append({
            "role": role,
            "content": content
        })

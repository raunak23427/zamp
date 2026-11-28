from typing import Optional

from pydantic import BaseModel, Field


class FieldValue(BaseModel):
    value: Optional[str] = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence: Optional[str] = None


class LineItem(BaseModel):
    item_code: str
    description: str
    quantity: float
    unit_price: float
    amount: float
    evidence: str


class InvoiceData(BaseModel):
    vendor: FieldValue = Field(default_factory=FieldValue)
    invoice_number: FieldValue = Field(default_factory=FieldValue)
    invoice_date: FieldValue = Field(default_factory=FieldValue)
    po_number: FieldValue = Field(default_factory=FieldValue)
    currency: FieldValue = Field(default_factory=FieldValue)
    subtotal: FieldValue = Field(default_factory=FieldValue)
    tax: FieldValue = Field(default_factory=FieldValue)
    shipping: FieldValue = Field(default_factory=FieldValue)
    other_charges: FieldValue = Field(default_factory=FieldValue)
    total: FieldValue = Field(default_factory=FieldValue)
    bank_last4: FieldValue = Field(default_factory=FieldValue)
    due_date: FieldValue = Field(default_factory=FieldValue)
    payment_terms: FieldValue = Field(default_factory=FieldValue)
    vendor_address: FieldValue = Field(default_factory=FieldValue)
    vendor_tax_id: FieldValue = Field(default_factory=FieldValue)
    ap_contact: FieldValue = Field(default_factory=FieldValue)
    bill_to: FieldValue = Field(default_factory=FieldValue)
    bill_to_address: FieldValue = Field(default_factory=FieldValue)
    ship_to: FieldValue = Field(default_factory=FieldValue)
    ship_to_address: FieldValue = Field(default_factory=FieldValue)
    service_address: FieldValue = Field(default_factory=FieldValue)
    remit_to: FieldValue = Field(default_factory=FieldValue)
    buyer_contact: FieldValue = Field(default_factory=FieldValue)
    order_reference: FieldValue = Field(default_factory=FieldValue)
    service_period: FieldValue = Field(default_factory=FieldValue)
    tax_rate: FieldValue = Field(default_factory=FieldValue)
    tax_treatment: FieldValue = Field(default_factory=FieldValue)
    line_items: list[LineItem] = Field(default_factory=list)


class RuleResult(BaseModel):
    rule: str
    status: str
    reason: str
    evidence: dict = Field(default_factory=dict)


from sqlalchemy import Column, Integer, String, DateTime, Text, ForeignKey, JSON
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base


class LabelSet(Base):
    """标签库 / 标签集 — reusable named collection of labels.

    Referenced by label-selection, 2D box, and 3D cuboid annotation methods
    (参数配置「标签来源：标签库中选择」). `labels` is a list of
    {name, color, key?, value?} dicts. `modality` is an optional hint used to
    filter which sets are offered for a given task modality.
    """
    __tablename__ = "label_sets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    modality = Column(String(20), nullable=True)   # text|image|audio|video|point_cloud|None(通用)
    labels = Column(JSON, default=list)            # [{name, color, key?, value?}]
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    creator = relationship("User", backref="label_sets")

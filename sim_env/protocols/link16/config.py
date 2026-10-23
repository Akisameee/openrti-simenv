from pydantic import BaseModel, ConfigDict, Field, model_validator


class Link16NetworkConfig(BaseModel):
    """单终端、预配置时隙网络的入网与周期发布参数。"""

    ntr_uid: int = Field(ge=0, lt=1 << 15, strict=True)
    radio_index: int = Field(0, ge=0, strict=True)
    entry_interval: float = Field(12.0, gt=0, allow_inf_nan=False)
    ppli_interval: float = Field(12.0, gt=0, allow_inf_nan=False)
    participant_timeout: float = Field(60.0, gt=0, allow_inf_nan=False)
    model_config = ConfigDict(extra='forbid')

    @model_validator(mode='after')
    def validate_timeout(self) -> 'Link16NetworkConfig':
        if self.participant_timeout <= self.ppli_interval:
            raise ValueError('participant_timeout must exceed ppli_interval')
        return self

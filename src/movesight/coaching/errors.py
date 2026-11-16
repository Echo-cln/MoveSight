"""Canonical error type with a convenient optional message."""
from movesight.contracts.validation import ContractError as PublicContractError
class ContractError(PublicContractError):
    def __init__(self,code,message=""):
        super().__init__(code,message)

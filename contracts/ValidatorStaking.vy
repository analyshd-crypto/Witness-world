# pragma version ^0.4.0
"""
@title Undeployed Vyper validator staking sketch (TRION Part 11/15, L4.9)
@notice Not compiled on this machine and not audited. Local accounting sketch
        only; no real funds, no formal verification, no mainnet deployment.
"""

event ValidatorRegistered:
    validator: indexed(address)
    stake: uint256

event IncidentOpened:
    incident_id: indexed(uint256)
    validator: indexed(address)
    amount: uint256

event DisputeOpened:
    dispute_id: indexed(uint256)
    incident_id: indexed(uint256)
    challenger: indexed(address)
    bond: uint256

event DisputeResolved:
    dispute_id: indexed(uint256)
    upheld: bool
    slashed: uint256
    bond_returned: uint256

DISPUTE_WINDOW: public(constant(uint256)) = 72 * 3600
BPS: public(constant(uint256)) = 10_000

owner: public(address)
incident_count: public(uint256)
dispute_count: public(uint256)
stake: public(HashMap[address, uint256])
active: public(HashMap[address, bool])
incident_validator: public(HashMap[uint256, address])
incident_amount: public(HashMap[uint256, uint256])
incident_status: public(HashMap[uint256, uint256])  # 1 pending, 2 upheld, 3 reversed
incident_deadline: public(HashMap[uint256, uint256])
dispute_incident: public(HashMap[uint256, uint256])
dispute_bond: public(HashMap[uint256, uint256])
dispute_resolved: public(HashMap[uint256, bool])


@deploy
def __init__():
    self.owner = msg.sender


@external
@payable
def register_validator():
    assert not self.active[msg.sender], "already registered"
    assert msg.value > 0, "stake required"
    self.stake[msg.sender] = msg.value
    self.active[msg.sender] = True
    log ValidatorRegistered(validator=msg.sender, stake=msg.value)


@external
@payable
def add_stake():
    assert self.active[msg.sender], "not active"
    assert msg.value > 0, "stake required"
    self.stake[msg.sender] += msg.value


@internal
@pure
def _slash_rate(condition: uint256, below_days: uint256, uptime_shortfall: uint256) -> uint256:
    # 1 coordinated attack 50%, 2 sustained low accuracy 3%/30d,
    # 3 hardware failure 10%, 4 uptime failure 0.1%/day, 5 sybil cluster 25%
    if condition == 1:
        return 5000
    if condition == 2:
        windows: uint256 = (below_days + 29) // 30
        return min(10000, windows * 300)
    if condition == 3:
        return 1000
    if condition == 4:
        return min(10000, uptime_shortfall * 10)
    if condition == 5:
        return 2500
    return 0


@external
def open_incident(validator: address, condition: uint256, below_days: uint256, uptime_shortfall: uint256) -> uint256:
    assert msg.sender == self.owner, "not local reviewer"
    assert self.active[validator], "unknown validator"
    rate: uint256 = self._slash_rate(condition, below_days, uptime_shortfall)
    self.incident_count += 1
    incident_id: uint256 = self.incident_count
    self.incident_validator[incident_id] = validator
    self.incident_amount[incident_id] = (self.stake[validator] * rate) // 10000
    self.incident_status[incident_id] = 1
    self.incident_deadline[incident_id] = block.timestamp + DISPUTE_WINDOW
    log IncidentOpened(incident_id=incident_id, validator=validator, amount=self.incident_amount[incident_id])
    return incident_id


@external
@payable
def open_dispute(incident_id: uint256) -> uint256:
    assert self.incident_validator[incident_id] == msg.sender, "not validator owner"
    assert self.incident_status[incident_id] == 1, "not disputable"
    assert block.timestamp <= self.incident_deadline[incident_id], "window closed"
    assert msg.value > 0, "bond required"
    self.dispute_count += 1
    dispute_id: uint256 = self.dispute_count
    self.dispute_incident[dispute_id] = incident_id
    self.dispute_bond[dispute_id] = msg.value
    log DisputeOpened(dispute_id=dispute_id, incident_id=incident_id, challenger=msg.sender, bond=msg.value)
    return dispute_id


@external
def resolve_dispute(dispute_id: uint256, uphold: bool):
    assert msg.sender == self.owner, "not local reviewer"
    assert not self.dispute_resolved[dispute_id], "already resolved"
    self.dispute_resolved[dispute_id] = True
    incident_id: uint256 = self.dispute_incident[dispute_id]
    slashed: uint256 = 0
    returned: uint256 = 0
    if uphold:
        self.incident_status[incident_id] = 3
        returned = self.dispute_bond[dispute_id]
        send(msg.sender, returned)
    else:
        self.incident_status[incident_id] = 2
        validator: address = self.incident_validator[incident_id]
        slashed = self.incident_amount[incident_id]
        self.stake[validator] -= slashed
    log DisputeResolved(dispute_id=dispute_id, upheld=uphold, slashed=slashed, bond_returned=returned)

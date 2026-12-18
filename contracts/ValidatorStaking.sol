// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.20;

/// @notice Undeployed and unaudited staking/slashing sketch for TRION L4.9.
/// @dev This file has not been compiled on this machine (no solc installed),
/// has no formal verification, and must not be deployed without an audit and
/// legal review. It models local accounting units only and holds no real funds.
contract ValidatorStaking {
    enum IncidentStatus { None, PendingDispute, Upheld, Reversed }
    enum Condition {
        CoordinatedAttack,
        SustainedLowAccuracy,
        HardwareSecurityFailure,
        UptimeFailure,
        SybilCluster
    }

    struct Validator {
        uint256 stake;
        bool active;
        uint8 continent;
        bytes32 jurisdiction;
    }

    struct Incident {
        address validator;
        Condition condition;
        uint256 amount;
        IncidentStatus status;
        uint64 createdAt;
        uint64 challengeDeadline;
    }

    struct Dispute {
        uint256 incidentId;
        address challenger;
        uint256 bond;
        bool resolved;
        bool upheld;
    }

    uint64 public constant DISPUTE_WINDOW = 72 hours;
    uint256 public constant BPS = 10_000;

    address public owner;
    uint256 public incidentCount;
    uint256 public disputeCount;
    mapping(address => Validator) public validators;
    mapping(uint256 => Incident) public incidents;
    mapping(uint256 => Dispute) public disputes;

    event ValidatorRegistered(address indexed validator, uint256 stake, uint8 continent);
    event StakeChanged(address indexed validator, uint256 stake);
    event IncidentOpened(uint256 indexed incidentId, address indexed validator, Condition condition, uint256 amount);
    event DisputeOpened(uint256 indexed disputeId, uint256 indexed incidentId, address indexed challenger, uint256 bond);
    event DisputeResolved(uint256 indexed disputeId, bool upheld, uint256 amountSlashed, uint256 bondReturned);

    modifier onlyOwner() {
        require(msg.sender == owner, "not local reviewer");
        _;
    }

    constructor() {
        owner = msg.sender;
    }

    function registerValidator(uint8 continent, bytes32 jurisdiction) external payable {
        require(!validators[msg.sender].active, "already registered");
        require(msg.value > 0, "stake required");
        validators[msg.sender] = Validator({
            stake: msg.value,
            active: true,
            continent: continent,
            jurisdiction: jurisdiction
        });
        emit ValidatorRegistered(msg.sender, msg.value, continent);
    }

    function addStake() external payable {
        require(validators[msg.sender].active, "not active");
        require(msg.value > 0, "stake required");
        validators[msg.sender].stake += msg.value;
        emit StakeChanged(msg.sender, validators[msg.sender].stake);
    }

    /// @notice Slash rates mirror protocol.validator_slash_amount in basis points.
    function slashRate(Condition condition, uint256 belowThresholdDays, uint256 uptimeShortfallDays)
        public
        pure
        returns (uint256)
    {
        if (condition == Condition.CoordinatedAttack) return 5_000;
        if (condition == Condition.HardwareSecurityFailure) return 1_000;
        if (condition == Condition.SybilCluster) return 2_500;
        if (condition == Condition.SustainedLowAccuracy) {
            uint256 windows = belowThresholdDays == 0 ? 0 : (belowThresholdDays + 29) / 30;
            uint256 rate = windows * 300;
            return rate > BPS ? BPS : rate;
        }
        if (condition == Condition.UptimeFailure) {
            uint256 rate = uptimeShortfallDays * 10;
            return rate > BPS ? BPS : rate;
        }
        return 0;
    }

    /// @notice Records a proposed slash without transferring funds.
    function openIncident(
        address validator,
        Condition condition,
        uint256 belowThresholdDays,
        uint256 uptimeShortfallDays
    ) external onlyOwner returns (uint256 incidentId) {
        Validator storage item = validators[validator];
        require(item.active, "unknown validator");
        uint256 rate = slashRate(condition, belowThresholdDays, uptimeShortfallDays);
        uint256 amount = (item.stake * rate) / BPS;
        incidentId = ++incidentCount;
        incidents[incidentId] = Incident({
            validator: validator,
            condition: condition,
            amount: amount,
            status: IncidentStatus.PendingDispute,
            createdAt: uint64(block.timestamp),
            challengeDeadline: uint64(block.timestamp + DISPUTE_WINDOW)
        });
        emit IncidentOpened(incidentId, validator, condition, amount);
    }

    /// @notice The validator owner stakes a bond inside the 72-hour window.
    function openDispute(uint256 incidentId) external payable returns (uint256 disputeId) {
        Incident storage incident = incidents[incidentId];
        require(incident.validator == msg.sender, "not validator owner");
        require(incident.status == IncidentStatus.PendingDispute, "not disputable");
        require(block.timestamp <= incident.challengeDeadline, "window closed");
        require(msg.value > 0, "bond required");
        disputeId = ++disputeCount;
        disputes[disputeId] = Dispute({
            incidentId: incidentId,
            challenger: msg.sender,
            bond: msg.value,
            resolved: false,
            upheld: false
        });
        emit DisputeOpened(disputeId, incidentId, msg.sender, msg.value);
    }

    /// @notice Local reviewer resolves a dispute. Upheld reverses the slash.
    function resolveDispute(uint256 disputeId, bool uphold) external onlyOwner {
        Dispute storage dispute = disputes[disputeId];
        require(!dispute.resolved, "already resolved");
        dispute.resolved = true;
        dispute.upheld = uphold;
        Incident storage incident = incidents[dispute.incidentId];
        uint256 slashed = 0;
        uint256 returnedBond = 0;
        if (uphold) {
            incident.status = IncidentStatus.Reversed;
            returnedBond = dispute.bond;
            (bool okBond, ) = payable(dispute.challenger).call{value: returnedBond}("");
            require(okBond, "bond transfer failed");
        } else {
            incident.status = IncidentStatus.Upheld;
            slashed = incident.amount;
            validators[incident.validator].stake -= slashed;
        }
        emit DisputeResolved(disputeId, uphold, slashed, returnedBond);
    }
}

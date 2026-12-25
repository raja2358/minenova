// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {MerkleProof} from "@openzeppelin/contracts/utils/cryptography/MerkleProof.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";

/**
 * @title MineNovaAirdrop
 * @notice BNB Chain Merkle airdrop with explicit BNB or BEP-20 USDT claim fees.
 * Fees are transferred to the published treasury address; network gas is separate.
 */
contract MineNovaAirdrop is ReentrancyGuard {
    using SafeERC20 for IERC20;

    IERC20 public immutable token;
    IERC20 public immutable feeToken;
    bytes32 public immutable merkleRoot;
    uint256 public immutable allocation;
    address payable public immutable treasury;
    uint256 public immutable bnbClaimFee;
    uint256 public immutable usdtClaimFee;
    mapping(uint256 => uint256) private claimedBitMap;

    event Claimed(
        uint256 indexed index,
        address indexed account,
        uint256 amount,
        address indexed feeAsset,
        uint256 feeAmount
    );

    constructor(
        address tokenAddress,
        bytes32 root,
        uint256 totalAllocation,
        address feeTokenAddress,
        address payable treasuryAddress,
        uint256 bnbFeeWei,
        uint256 usdtFeeBaseUnits
    ) {
        require(tokenAddress != address(0), "Invalid token");
        require(root != bytes32(0), "Invalid Merkle root");
        require(totalAllocation > 0, "Invalid allocation");
        require(feeTokenAddress != address(0), "Invalid fee token");
        require(treasuryAddress != address(0), "Invalid treasury");
        require(bnbFeeWei > 0, "Invalid BNB fee");
        require(usdtFeeBaseUnits > 0, "Invalid USDT fee");

        token = IERC20(tokenAddress);
        merkleRoot = root;
        allocation = totalAllocation;
        feeToken = IERC20(feeTokenAddress);
        treasury = treasuryAddress;
        bnbClaimFee = bnbFeeWei;
        usdtClaimFee = usdtFeeBaseUnits;
    }

    function isClaimed(uint256 index) public view returns (bool) {
        uint256 wordIndex = index / 256;
        uint256 bitIndex = index % 256;
        uint256 word = claimedBitMap[wordIndex];
        uint256 mask = (1 << bitIndex);
        return (word & mask) == mask;
    }

    function claimWithBNB(
        uint256 index,
        address account,
        uint256 amount,
        bytes32[] calldata merkleProof
    ) external payable nonReentrant {
        require(msg.value == bnbClaimFee, "Incorrect BNB fee");
        (bool sent, ) = treasury.call{value: msg.value}("");
        require(sent, "BNB fee transfer failed");
        _claim(index, account, amount, merkleProof, address(0), msg.value);
    }

    function claimWithUSDT(
        uint256 index,
        address account,
        uint256 amount,
        bytes32[] calldata merkleProof
    ) external nonReentrant {
        feeToken.safeTransferFrom(msg.sender, treasury, usdtClaimFee);
        _claim(index, account, amount, merkleProof, address(feeToken), usdtClaimFee);
    }

    function _claim(
        uint256 index,
        address account,
        uint256 amount,
        bytes32[] calldata merkleProof,
        address feeAsset,
        uint256 feeAmount
    ) internal {
        require(account == msg.sender, "Claim for wallet only");
        require(!isClaimed(index), "Already claimed");

        bytes32 leaf = keccak256(bytes.concat(keccak256(abi.encode(index, account, amount))));
        require(MerkleProof.verify(merkleProof, merkleRoot, leaf), "Invalid proof");

        uint256 wordIndex = index / 256;
        uint256 bitIndex = index % 256;
        claimedBitMap[wordIndex] |= (1 << bitIndex);

        token.safeTransfer(account, amount);
        emit Claimed(index, account, amount, feeAsset, feeAmount);
    }
}

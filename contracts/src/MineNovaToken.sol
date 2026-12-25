// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";

/**
 * @title MineNovaToken
 * @notice Fixed-supply NOVA token for the MineNova BNB Chain testnet launch.
 * The deployer receives the initial supply and can fund the airdrop distributor.
 */
contract MineNovaToken is ERC20 {
    uint256 public constant INITIAL_SUPPLY = 1_000_000_000 ether;

    constructor() ERC20("MineNova", "NOVA") {
        _mint(msg.sender, INITIAL_SUPPLY);
    }
}

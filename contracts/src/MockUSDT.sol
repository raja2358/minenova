// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

// Test-only mock. Never use this as a production stablecoin.
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";

contract MockUSDT is ERC20 {
    constructor() ERC20("Mock USDT", "mUSDT") {}

    function mint(address to, uint256 amount) external {
        _mint(to, amount);
    }
}

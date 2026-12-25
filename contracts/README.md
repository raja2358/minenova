# MineNova NOVA testnet airdrop contracts

## Current scope
These contracts are a testnet implementation only. They do not deploy themselves and do not contain private keys.

- `MineNovaToken.sol`: fixed supply of 1,000,000,000 NOVA (18 decimals), minted to the deployer.
- `MineNovaAirdrop.sol`: one-time claims verified by a Merkle proof. Each leaf uses OpenZeppelin StandardMerkleTree's double-hashed leaf format.

## Important distribution rule
The 1 billion NOVA allocation must be divided proportionally using a frozen, reviewed snapshot:
`user allocation = (user eligible points / total eligible points) * 1,000,000,000 NOVA`.

Only wallets that have completed server-side ownership verification should be included. The Merkle generator now rejects any input row unless `wallet_verified` is exactly `true`. Its input file must contain rows shaped like:

```json
[
  {
    "address": "0xYourVerifiedWalletAddress",
    "points": "1000",
    "wallet_verified": true
  }
]
```

The `wallet_verified` field must come from the server-side verification status, not a user-supplied claim. Do not publish Telegram user IDs or usernames in the Merkle data. Publish only wallet addresses and claim amounts. Define and announce a campaign cutoff before generating the snapshot. The generator validates addresses, rejects zero/duplicate addresses and non-positive points, and checks that total allocations equal exactly 1 billion NOVA base units.

## Deployment sequence (BNB Smart Chain Testnet)
1. Compile both contracts with Solidity 0.8.24 and OpenZeppelin Contracts 5.x.
2. Deploy `MineNovaToken`. The deployer receives 1,000,000,000 NOVA.
3. Export a frozen snapshot containing only server-verified wallets and their eligible points; independently review the export.
4. Generate the Merkle tree and review the root, claim count, and exact total allocation.
5. Deploy `MineNovaAirdrop` with the token address, Merkle root, and allocation in token base units.
6. Transfer the exact allocation from the token deployer to the airdrop contract.
7. Test claims using test wallets and verify balances/events before announcing the claim URL.

## Safety
- Never enter a seed phrase or private key into GitHub, this repository, a website, or ChatGPT.
- Deploy only from a wallet you control, using BNB testnet funds.
- Test the full claim flow before considering any mainnet deployment.
- A Merkle root is permanent in this contract; do not deploy until the snapshot and proof files have been independently checked.

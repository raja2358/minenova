# MineNova NOVA testnet airdrop contracts

## Current scope
These contracts are a testnet implementation only. They do not deploy themselves and do not contain private keys.

- `MineNovaToken.sol`: fixed supply of 1,000,000,000 NOVA (18 decimals), minted to the deployer.
- `MineNovaAirdrop.sol`: one-time claims verified by a Merkle proof. Each leaf is
  `keccak256(abi.encode(index, walletAddress, amount))`.

## Important distribution rule
The 1 billion NOVA allocation must be divided proportionally using a frozen, reviewed snapshot:
`user allocation = (user eligible points / total eligible points) * 1,000,000,000 NOVA`.

Only wallets that have completed server-side ownership verification should be included. Do not publish Telegram user IDs or usernames in the Merkle data. Publish only wallet addresses and claim amounts. Define and announce a campaign cutoff before generating the snapshot.

## Deployment sequence (BNB Smart Chain Testnet)
1. Compile both contracts with Solidity 0.8.24 and OpenZeppelin Contracts 5.x.
2. Deploy `MineNovaToken`. The deployer receives 1,000,000,000 NOVA.
3. Generate the final eligible-wallet allocation file and Merkle tree off-chain; review that allocations sum to exactly 1,000,000,000 NOVA (subject to documented rounding).
4. Deploy `MineNovaAirdrop` with the token address, Merkle root, and allocation in token base units.
5. Transfer the exact allocation from the token deployer to the airdrop contract.
6. Test claims using test wallets and verify balances/events before announcing the claim URL.

## Safety
- Never enter a seed phrase or private key into GitHub, this repository, a website, or ChatGPT.
- Deploy only from a wallet you control, using BNB testnet funds.
- Test the full claim flow before considering any mainnet deployment.
- A Merkle root is permanent in this contract; do not deploy until the snapshot and proof files have been independently checked.

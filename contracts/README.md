# MineNova NOVA testnet airdrop contracts

## Current scope
These contracts are a testnet implementation only. They do not deploy themselves and do not contain private keys.

- `MineNovaToken.sol`: fixed supply of 1,000,000,000 NOVA (18 decimals), minted to the deployer.
- `MineNovaAirdrop.sol`: one-time Merkle-proof claims with BNB or BEP-20 USDT claim-fee paths.
- `MockUSDT.sol`: test-only mock token for local tests. Never use it as a production stablecoin.

## Claim fee behavior
- BNB claims require the exact configured `bnbClaimFee`; the contract forwards it to the configured treasury address.
- USDT claims require an ERC-20 approval followed by the claim transaction; the contract transfers the configured `usdtClaimFee` directly to the treasury.
- Network gas is separate and is paid by the member's wallet.
- The contract uses fixed fee amounts. It does not dynamically convert USD to BNB. A live $11.11 equivalent requires a trusted price quote and a carefully managed update/redeployment policy before launch.
- The intended USDT fee is 8 USDT. Confirm the actual token decimals and contract address on the target network before configuring base units.
- Ethereum Mainnet ETH payments are NOT implemented by this BNB Chain contract. They require a separate Ethereum payment verifier and a secure cross-chain authorization design before a BNB Chain NOVA claim can be released. Do not display ETH as an active payment method yet.

## Important distribution rule
The 1 billion NOVA allocation must be divided proportionally using a frozen, reviewed snapshot:
`user allocation = (user eligible points / total eligible points) * 1,000,000,000 NOVA`.

Only wallets that have completed server-side ownership verification should be included. The Merkle generator rejects any input row unless `wallet_verified` is exactly `true`. Manual address saving is not ownership verification. Do not publish Telegram user IDs or usernames in the Merkle data. Publish only wallet addresses and claim amounts. Define and announce a campaign cutoff before generating the snapshot. The generator validates addresses, rejects zero/duplicate addresses and non-positive points, and checks that total allocations equal exactly 1 billion NOVA base units.

## Deployment sequence (BNB Smart Chain Testnet)
1. Compile contracts with Solidity 0.8.24 and OpenZeppelin Contracts 5.x.
2. Deploy `MineNovaToken`. The deployer receives 1,000,000,000 NOVA.
3. Export a frozen snapshot containing only server-verified wallets and their eligible points; independently review the export.
4. Generate the Merkle tree and review the root, claim count, and exact total allocation.
5. Configure a verified testnet USDT token, treasury address, USDT fee base units and fixed BNB fee in `contracts/.env`.
6. Deploy `MineNovaAirdrop` with the token address, Merkle root, allocation and fee configuration.
7. Transfer the exact allocation from the token deployer to the airdrop contract.
8. Test BNB and USDT fee payment, claim transfer, incorrect fee, wrong wallet and replay protection before announcing any claim URL.

## Safety
- Never enter a seed phrase or private key into GitHub, this repository, a website, or ChatGPT.
- Deploy only from a wallet you control, using BNB testnet funds.
- Test the full flow before considering any mainnet deployment.
- A Merkle root and fee configuration are permanent in this contract; do not deploy until the snapshot, proof files, token address, fee amounts and treasury address have been independently checked.

const { ethers } = require("hardhat");

async function main() {
  if (!process.env.DEPLOYER_PRIVATE_KEY) {
    throw new Error("Set DEPLOYER_PRIVATE_KEY in contracts/.env locally. Never commit or share it.");
  }
  const root = process.env.AIRDROP_MERKLE_ROOT;
  const allocation = process.env.AIRDROP_ALLOCATION;
  if (!root || !allocation) {
    throw new Error("Set AIRDROP_MERKLE_ROOT and AIRDROP_ALLOCATION after the final eligible-wallet snapshot has been reviewed.");
  }
  if (!/^0x[0-9a-fA-F]{64}$/.test(root)) throw new Error("AIRDROP_MERKLE_ROOT must be a 32-byte hex root.");
  if (BigInt(allocation) <= 0n) throw new Error("AIRDROP_ALLOCATION must be a positive integer in token base units.");

  const [deployer] = await ethers.getSigners();
  console.log("Deploying with:", deployer.address);

  const Token = await ethers.getContractFactory("MineNovaToken");
  const token = await Token.deploy();
  await token.waitForDeployment();
  const tokenAddress = await token.getAddress();
  console.log("NOVA token:", tokenAddress);
  console.log("Total supply:", (await token.totalSupply()).toString());

  const Airdrop = await ethers.getContractFactory("MineNovaAirdrop");
  const airdrop = await Airdrop.deploy(tokenAddress, root, allocation);
  await airdrop.waitForDeployment();
  const airdropAddress = await airdrop.getAddress();
  console.log("Airdrop contract:", airdropAddress);

  const funding = await token.transfer(airdropAddress, allocation);
  await funding.wait();
  console.log("Airdrop funded with:", allocation, "base units");
  console.log("Save both contract addresses and verify them on the BNB testnet explorer.");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

const { ethers } = require("hardhat");

async function main() {
  if (!process.env.DEPLOYER_PRIVATE_KEY) {
    throw new Error("Set DEPLOYER_PRIVATE_KEY in contracts/.env locally. Never commit or share it.");
  }
  const [deployer] = await ethers.getSigners();
  console.log("Deploying with:", deployer.address);
  const Token = await ethers.getContractFactory("MineNovaToken");
  const token = await Token.deploy();
  await token.waitForDeployment();
  console.log("NOVA token:", await token.getAddress());
  console.log("Total supply:", (await token.totalSupply()).toString());
  console.log("NEXT: generate and review the eligible-wallet Merkle tree, deploy MineNovaAirdrop with its root and exact allocation, then fund it.");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

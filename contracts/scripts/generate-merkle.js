const fs = require("node:fs");
const path = require("node:path");
const { StandardMerkleTree } = require("@openzeppelin/merkle-tree");
const { ethers } = require("ethers");

const inputPath = process.argv[2] || "eligible.json";
const outputPath = process.argv[3] || "merkle-output.json";
const TOTAL_ALLOCATION = ethers.parseUnits("1000000000", 18);

function main() {
  const rows = JSON.parse(fs.readFileSync(path.resolve(inputPath), "utf8"));
  if (!Array.isArray(rows) || rows.length === 0) throw new Error("Input must be a non-empty JSON array.");

  const seen = new Set();
  const normalized = rows.map((row, index) => {
    if (row.wallet_verified !== true) {
      throw new Error("Wallet must be server-verified before inclusion (row " + index + ").");
    }
    const address = ethers.getAddress(row.address);
    if (address === ethers.ZeroAddress) throw new Error("Zero address is not eligible.");
    if (seen.has(address.toLowerCase())) throw new Error("Duplicate wallet: " + address);
    seen.add(address.toLowerCase());
    const points = BigInt(row.points);
    if (points <= 0n) throw new Error("Points must be positive for " + address);
    return { address, points, index };
  });

  const totalPoints = normalized.reduce((sum, row) => sum + row.points, 0n);
  let distributed = 0n;
  const allocations = normalized.map((row, index) => {
    const amount = index === normalized.length - 1
      ? TOTAL_ALLOCATION - distributed
      : (TOTAL_ALLOCATION * row.points) / totalPoints;
    distributed += amount;
    return { index, address: row.address, points: row.points.toString(), amount: amount.toString() };
  });

  if (distributed !== TOTAL_ALLOCATION) throw new Error("Allocation does not equal the configured total.");

  const values = allocations.map((row) => [row.index, row.address, row.amount]);
  const tree = StandardMerkleTree.of(values, ["uint256", "address", "uint256"]);
  const claims = allocations.map((row) => ({
    index: row.index,
    address: row.address,
    points: row.points,
    amount: row.amount,
    proof: tree.getProof(row.index)
  }));

  const output = {
    chainId: 97,
    token: "NOVA",
    totalEligiblePoints: totalPoints.toString(),
    totalAllocation: TOTAL_ALLOCATION.toString(),
    merkleRoot: tree.root,
    claimCount: claims.length,
    claims
  };
  fs.writeFileSync(path.resolve(outputPath), JSON.stringify(output, null, 2));
  console.log("Merkle root:", tree.root);
  console.log("Eligible wallets:", claims.length);
  console.log("Allocation (wei):", TOTAL_ALLOCATION.toString());
  console.log("Wrote:", outputPath);
}

main();

const { expect } = require("chai");
const { ethers } = require("hardhat");
const { StandardMerkleTree } = require("@openzeppelin/merkle-tree");

describe("MineNova testnet contracts", function () {
  async function deployFixture() {
    const [owner, alice, bob, stranger] = await ethers.getSigners();
    const Token = await ethers.getContractFactory("MineNovaToken");
    const token = await Token.deploy();
    await token.waitForDeployment();

    const allocation = ethers.parseUnits("1000", 18);
    const values = [
      [0, alice.address, ethers.parseUnits("600", 18).toString()],
      [1, bob.address, ethers.parseUnits("400", 18).toString()]
    ];
    const tree = StandardMerkleTree.of(values, ["uint256", "address", "uint256"]);

    const Airdrop = await ethers.getContractFactory("MineNovaAirdrop");
    const airdrop = await Airdrop.deploy(await token.getAddress(), tree.root, allocation);
    await airdrop.waitForDeployment();
    await token.transfer(await airdrop.getAddress(), allocation);

    return { owner, alice, bob, stranger, token, airdrop, tree, allocation };
  }

  it("mints exactly one billion NOVA to deployer", async function () {
    const { owner, token, airdrop, allocation } = await deployFixture();
    const expected = ethers.parseUnits("1000000000", 18);
    expect(await token.totalSupply()).to.equal(expected);
    expect(await token.balanceOf(owner.address)).to.equal(expected - allocation);
    expect(await token.balanceOf(await airdrop.getAddress())).to.equal(allocation);
  });

  it("allows an eligible wallet to claim its exact allocation", async function () {
    const { alice, token, airdrop, tree } = await deployFixture();
    const amount = ethers.parseUnits("600", 18);
    const proof = tree.getProof(0);
    await airdrop.connect(alice).claim(0, alice.address, amount, proof);
    expect(await token.balanceOf(alice.address)).to.equal(amount);
    expect(await airdrop.isClaimed(0)).to.equal(true);
  });

  it("rejects a claim submitted by a different wallet", async function () {
    const { alice, stranger, airdrop, tree } = await deployFixture();
    const amount = ethers.parseUnits("600", 18);
    await expect(
      airdrop.connect(stranger).claim(0, alice.address, amount, tree.getProof(0))
    ).to.be.revertedWith("Claim for wallet only");
  });

  it("prevents the same allocation from being claimed twice", async function () {
    const { alice, airdrop, tree } = await deployFixture();
    const amount = ethers.parseUnits("600", 18);
    const proof = tree.getProof(0);
    await airdrop.connect(alice).claim(0, alice.address, amount, proof);
    await expect(
      airdrop.connect(alice).claim(0, alice.address, amount, proof)
    ).to.be.revertedWith("Already claimed");
  });

  it("rejects a modified claim amount", async function () {
    const { alice, airdrop, tree } = await deployFixture();
    await expect(
      airdrop.connect(alice).claim(0, alice.address, ethers.parseUnits("601", 18), tree.getProof(0))
    ).to.be.revertedWith("Invalid proof");
  });
});

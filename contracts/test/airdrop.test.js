const { expect } = require("chai");
const { ethers } = require("hardhat");
const { StandardMerkleTree } = require("@openzeppelin/merkle-tree");

describe("MineNova testnet contracts and claim fees", function () {
  async function deployFixture() {
    const [owner, alice, bob, stranger, treasury] = await ethers.getSigners();
    const Token = await ethers.getContractFactory("MineNovaToken");
    const token = await Token.deploy();
    await token.waitForDeployment();

    const MockUSDT = await ethers.getContractFactory("MockUSDT");
    const usdt = await MockUSDT.deploy();
    await usdt.waitForDeployment();

    const allocation = ethers.parseUnits("1000", 18);
    const values = [
      [0, alice.address, ethers.parseUnits("600", 18).toString()],
      [1, bob.address, ethers.parseUnits("400", 18).toString()]
    ];
    const tree = StandardMerkleTree.of(values, ["uint256", "address", "uint256"]);
    const bnbFee = ethers.parseEther("0.01");
    const usdtFee = ethers.parseUnits("8", 18);

    const Airdrop = await ethers.getContractFactory("MineNovaAirdrop");
    const airdrop = await Airdrop.deploy(
      await token.getAddress(),
      tree.root,
      allocation,
      await usdt.getAddress(),
      treasury.address,
      bnbFee,
      usdtFee
    );
    await airdrop.waitForDeployment();
    await token.transfer(await airdrop.getAddress(), allocation);

    return { owner, alice, bob, stranger, treasury, token, usdt, airdrop, tree, allocation, bnbFee, usdtFee };
  }

  it("mints exactly one billion NOVA to deployer", async function () {
    const { owner, token, airdrop, allocation } = await deployFixture();
    const expected = ethers.parseUnits("1000000000", 18);
    expect(await token.totalSupply()).to.equal(expected);
    expect(await token.balanceOf(owner.address)).to.equal(expected - allocation);
    expect(await token.balanceOf(await airdrop.getAddress())).to.equal(allocation);
  });

  it("allows an eligible wallet to claim with exact BNB fee sent to treasury", async function () {
    const { alice, treasury, token, airdrop, tree, bnbFee } = await deployFixture();
    const amount = ethers.parseUnits("600", 18);
    const before = await ethers.provider.getBalance(treasury.address);
    await airdrop.connect(alice).claimWithBNB(0, alice.address, amount, tree.getProof(0), { value: bnbFee });
    expect(await token.balanceOf(alice.address)).to.equal(amount);
    expect(await ethers.provider.getBalance(treasury.address)).to.equal(before + bnbFee);
    expect(await airdrop.isClaimed(0)).to.equal(true);
  });

  it("rejects an incorrect BNB fee", async function () {
    const { alice, airdrop, tree, bnbFee } = await deployFixture();
    const amount = ethers.parseUnits("600", 18);
    await expect(
      airdrop.connect(alice).claimWithBNB(0, alice.address, amount, tree.getProof(0), { value: bnbFee - 1n })
    ).to.be.revertedWith("Incorrect BNB fee");
  });

  it("allows an eligible wallet to claim with USDT fee sent to treasury", async function () {
    const { alice, treasury, usdt, token, airdrop, tree, usdtFee } = await deployFixture();
    const amount = ethers.parseUnits("600", 18);
    await usdt.mint(alice.address, usdtFee);
    await usdt.connect(alice).approve(await airdrop.getAddress(), usdtFee);
    await airdrop.connect(alice).claimWithUSDT(0, alice.address, amount, tree.getProof(0));
    expect(await token.balanceOf(alice.address)).to.equal(amount);
    expect(await usdt.balanceOf(treasury.address)).to.equal(usdtFee);
    expect(await airdrop.isClaimed(0)).to.equal(true);
  });

  it("rejects a claim submitted by a different wallet", async function () {
    const { alice, stranger, airdrop, tree, bnbFee } = await deployFixture();
    const amount = ethers.parseUnits("600", 18);
    await expect(
      airdrop.connect(stranger).claimWithBNB(0, alice.address, amount, tree.getProof(0), { value: bnbFee })
    ).to.be.revertedWith("Claim for wallet only");
  });

  it("prevents the same allocation from being claimed twice", async function () {
    const { alice, airdrop, tree, bnbFee } = await deployFixture();
    const amount = ethers.parseUnits("600", 18);
    const proof = tree.getProof(0);
    await airdrop.connect(alice).claimWithBNB(0, alice.address, amount, proof, { value: bnbFee });
    await expect(
      airdrop.connect(alice).claimWithBNB(0, alice.address, amount, proof, { value: bnbFee })
    ).to.be.revertedWith("Already claimed");
  });

  it("rejects a modified claim amount", async function () {
    const { alice, airdrop, tree, bnbFee } = await deployFixture();
    await expect(
      airdrop.connect(alice).claimWithBNB(0, alice.address, ethers.parseUnits("601", 18), tree.getProof(0), { value: bnbFee })
    ).to.be.revertedWith("Invalid proof");
  });
});

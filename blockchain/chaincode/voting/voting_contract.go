package main

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"log"
	"math/big"
	"strings"

	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

const rfc3526PHex = "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1" +
	"29024E088A67CC74020BBEA63B139B22514A08798E3404DD" +
	"EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245" +
	"E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED" +
	"EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D" +
	"C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F" +
	"83655D23DCA3AD961C62F356208552BB9ED529077096966D" +
	"670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B" +
	"E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9" +
	"DE2BCBF6955817183995497CEA956AE515D2261898FA0510" +
	"15728E5A8AACAA68FFFFFFFFFFFFFFFF"

// SmartContract provides functions for managing encrypted ballots, ZKPs, and nullifiers
type SmartContract struct {
	contractapi.Contract
}

// ElectionMetadata represents the election configuration stored on-chain
type ElectionMetadata struct {
	ElectionID             string   `json:"election_id"`
	Title                  string   `json:"title"`
	Candidates             []string `json:"candidates"`
	PublicKeyN             string   `json:"public_key_n"`
	PublicKeyG             string   `json:"public_key_g"`
	AuthorityPubKey        string   `json:"authority_pub_key"`
	AuthorizedFinalizerMSP string   `json:"authorized_finalizer_msp"`
	BallotCount            int      `json:"ballot_count"`
	MerkleRoot             string   `json:"merkle_root"`
	TallyResults           []int    `json:"tally_results"`
	Status                 string   `json:"status"` // "ACTIVE", "CLOSED", "TALLIED"
}

// BallotRecord represents an accepted encrypted ballot
type BallotRecord struct {
	TxID            string `json:"tx_id"`
	ElectionID      string `json:"election_id"`
	Nullifier       string `json:"nullifier"`
	EncryptedVector string `json:"encrypted_vector"`
	ZKPProof        string `json:"zkp_proof"`
	BindingProof    string `json:"binding_proof"`
	Timestamp       string `json:"timestamp"`
}

type encryptedItem struct {
	Ciphertext string `json:"ciphertext"`
	Exponent   int    `json:"exponent"`
}

type bitProofItem struct {
	A0 string `json:"a0"`
	A1 string `json:"a1"`
	E0 string `json:"e0"`
	E1 string `json:"e1"`
	Z0 string `json:"z0"`
	Z1 string `json:"z1"`
}

type sumProofItem struct {
	A string `json:"a"`
	Z string `json:"z"`
}

type paillierZKP struct {
	Type        string         `json:"type"`
	KCandidates int            `json:"k_candidates"`
	ElectionID  string         `json:"election_id"`
	BitProofs   []bitProofItem `json:"bit_proofs"`
	SumProof    sumProofItem   `json:"sum_proof"`
}

type dleqBindingProof struct {
	CommitmentID     string `json:"commitment_id"`
	Nullifier        string `json:"nullifier"`
	NFPoint          string `json:"nf_point"`
	ElectionID       string `json:"election_id"`
	BallotCommitment string `json:"ballot_commitment"`
	Challenge        string `json:"challenge"`
	Response         string `json:"response"`
	T1               string `json:"t1"`
	T2               string `json:"t2"`
}

func sha256Hex(s string) string {
	sum := sha256.Sum256([]byte(s))
	return hex.EncodeToString(sum[:])
}

func challengeFromCtx(hCtx string, label string) *big.Int {
	digest := sha256Hex(hCtx + "|" + label)
	val, _ := new(big.Int).SetString(digest[:32], 16)
	return val
}

func verifyPaillierCDS94(zkpJSON string, encJSON string, pubKeyNStr string, electionID string, nullifier string, expectedCandidates int) error {
	var items []encryptedItem
	if err := json.Unmarshal([]byte(encJSON), &items); err != nil {
		return fmt.Errorf("invalid encrypted_vector JSON: %v", err)
	}
	if expectedCandidates > 0 && len(items) != expectedCandidates {
		return fmt.Errorf("ballot vector length %d does not match election candidate count %d", len(items), expectedCandidates)
	}
	var proof paillierZKP
	if err := json.Unmarshal([]byte(zkpJSON), &proof); err != nil {
		return fmt.Errorf("invalid zkp_proof JSON: %v", err)
	}
	if proof.Type != "PAILLIER_CDS94_NULLIFIER_V2" {
		return fmt.Errorf("unsupported ZKP type: %s", proof.Type)
	}
	if proof.ElectionID != electionID {
		return fmt.Errorf("ZKP election_id mismatch")
	}
	if proof.KCandidates <= 0 || proof.KCandidates != len(items) || len(proof.BitProofs) != len(items) {
		return fmt.Errorf("ZKP candidate count mismatch")
	}

	n, ok := new(big.Int).SetString(pubKeyNStr, 10)
	if !ok || n.Sign() <= 0 {
		return fmt.Errorf("invalid Paillier public key N")
	}
	n2 := new(big.Int).Mul(n, n)
	gInv := new(big.Int).Sub(n2, n)
	gInv.Add(gInv, big.NewInt(1))
	gInv.Mod(gInv, n2)

	challengeMod := new(big.Int).Lsh(big.NewInt(1), 128)
	one := big.NewInt(1)
	gcd := new(big.Int)

	ciphertexts := make([]*big.Int, len(items))
	for i, it := range items {
		c, ok := new(big.Int).SetString(it.Ciphertext, 10)
		if !ok || c.Sign() <= 0 || c.Cmp(n2) >= 0 {
			return fmt.Errorf("ciphertext %d out of range", i)
		}
		if gcd.GCD(nil, nil, c, n).Cmp(one) != 0 {
			return fmt.Errorf("ciphertext %d not coprime to n", i)
		}
		ciphertexts[i] = c
	}

	aSum, okA := new(big.Int).SetString(proof.SumProof.A, 10)
	zSum, okZ := new(big.Int).SetString(proof.SumProof.Z, 10)
	if !okA || !okZ || aSum.Sign() <= 0 || aSum.Cmp(n2) >= 0 || zSum.Sign() <= 0 || zSum.Cmp(n2) >= 0 {
		return fmt.Errorf("sum_proof values out of range")
	}
	if gcd.GCD(nil, nil, aSum, n).Cmp(one) != 0 || gcd.GCD(nil, nil, zSum, n).Cmp(one) != 0 {
		return fmt.Errorf("sum_proof values not coprime to n")
	}

	ctxParts := make([]string, 0, 3+len(items)+2*len(proof.BitProofs))
	ctxParts = append(ctxParts, "paillier-selection-v2", nullifier, electionID, n.String())
	for _, c := range ciphertexts {
		ctxParts = append(ctxParts, c.String())
	}
	for _, bp := range proof.BitProofs {
		a0, ok0 := new(big.Int).SetString(bp.A0, 10)
		a1, ok1 := new(big.Int).SetString(bp.A1, 10)
		if !ok0 || !ok1 {
			return fmt.Errorf("invalid bit_proof commitment")
		}
		ctxParts = append(ctxParts, a0.String(), a1.String())
	}
	ctxParts = append(ctxParts, aSum.String())
	hCtx := sha256Hex(strings.Join(ctxParts, "|"))

	cProd := big.NewInt(1)
	for idx, bp := range proof.BitProofs {
		a0, _ := new(big.Int).SetString(bp.A0, 10)
		a1, _ := new(big.Int).SetString(bp.A1, 10)
		e0, okE0 := new(big.Int).SetString(bp.E0, 10)
		e1, okE1 := new(big.Int).SetString(bp.E1, 10)
		z0, okZ0 := new(big.Int).SetString(bp.Z0, 10)
		z1, okZ1 := new(big.Int).SetString(bp.Z1, 10)
		if !okE0 || !okE1 || !okZ0 || !okZ1 {
			return fmt.Errorf("invalid bit_proof integer at %d", idx)
		}
		for _, v := range []*big.Int{a0, a1, z0, z1} {
			if v.Sign() <= 0 || v.Cmp(n2) >= 0 || gcd.GCD(nil, nil, v, n).Cmp(one) != 0 {
				return fmt.Errorf("bit_proof element out of Z_{n^2}^* at %d", idx)
			}
		}
		if e0.Sign() < 0 || e0.Cmp(challengeMod) >= 0 || e1.Sign() < 0 || e1.Cmp(challengeMod) >= 0 {
			return fmt.Errorf("bit_proof challenge out of range at %d", idx)
		}
		eK := challengeFromCtx(hCtx, fmt.Sprintf("%d", idx))
		eSum := new(big.Int).Add(e0, e1)
		eSum.Mod(eSum, challengeMod)
		if eSum.Cmp(eK) != 0 {
			return fmt.Errorf("bit_proof challenge sum mismatch at %d", idx)
		}

		cK := ciphertexts[idx]
		cProd.Mul(cProd, cK)
		cProd.Mod(cProd, n2)

		// Branch 0: z0^n == a0 * c_k^e0 mod n^2
		lhs0 := new(big.Int).Exp(z0, n, n2)
		rhs0 := new(big.Int).Exp(cK, e0, n2)
		rhs0.Mul(a0, rhs0)
		rhs0.Mod(rhs0, n2)
		if lhs0.Cmp(rhs0) != 0 {
			return fmt.Errorf("ZKP branch 0 verification failed at candidate %d", idx)
		}

		// Branch 1: z1^n == a1 * (c_k * g^-1)^e1 mod n^2
		uK := new(big.Int).Mul(cK, gInv)
		uK.Mod(uK, n2)
		lhs1 := new(big.Int).Exp(z1, n, n2)
		rhs1 := new(big.Int).Exp(uK, e1, n2)
		rhs1.Mul(a1, rhs1)
		rhs1.Mod(rhs1, n2)
		if lhs1.Cmp(rhs1) != 0 {
			return fmt.Errorf("ZKP branch 1 verification failed at candidate %d", idx)
		}
	}

	eSum := challengeFromCtx(hCtx, "SUM")
	ySum := new(big.Int).Mul(cProd, gInv)
	ySum.Mod(ySum, n2)
	lhsSum := new(big.Int).Exp(zSum, n, n2)
	rhsSum := new(big.Int).Exp(ySum, eSum, n2)
	rhsSum.Mul(aSum, rhsSum)
	rhsSum.Mod(rhsSum, n2)
	if lhsSum.Cmp(rhsSum) != 0 {
		return fmt.Errorf("ZKP sum-to-1 verification failed")
	}

	return nil
}

// ballotCommitment hashes the versioned transcript of the ordered integer ballot.
func ballotCommitment(electionID, modulus, encryptedVectorJSON string) (string, error) {
	var items []struct {
		Ciphertext string `json:"ciphertext"`
		Exponent   *int   `json:"exponent"`
	}
	if err := json.Unmarshal([]byte(encryptedVectorJSON), &items); err != nil {
		return "", fmt.Errorf("invalid encrypted ballot: %w", err)
	}
	fields := []string{"ballot-binding-v1", hex.EncodeToString([]byte(electionID)), modulus}
	for _, item := range items {
		if item.Exponent == nil || *item.Exponent != 0 || len(item.Ciphertext) == 0 || item.Ciphertext[0] == '0' ||
			strings.ContainsFunc(item.Ciphertext, func(r rune) bool { return r < '0' || r > '9' }) {
			return "", fmt.Errorf("expected a canonical positive integer ballot ciphertext")
		}
		fields = append(fields, item.Ciphertext)
	}
	return sha256Hex(strings.Join(fields, "|")), nil
}

func verifyDLEQAndCredential(bindingJSON string, credSigHex string, authPubKeyHex string, electionID string, nullifier string, expectedCommitment string) error {
	var bp dleqBindingProof
	if err := json.Unmarshal([]byte(bindingJSON), &bp); err != nil {
		return fmt.Errorf("invalid binding_proof JSON: %v", err)
	}
	if bp.ElectionID != electionID || !strings.EqualFold(bp.Nullifier, nullifier) {
		return fmt.Errorf("binding_proof metadata mismatch")
	}

	if bp.BallotCommitment != expectedCommitment {
		return fmt.Errorf("binding proof does not match the encrypted ballot")
	}

	// Require Ed25519 authority signature verification
	pubBytes, err := hex.DecodeString(authPubKeyHex)
	if err != nil || len(pubBytes) != ed25519.PublicKeySize {
		return fmt.Errorf("invalid or missing election authority public key")
	}
	sigBytes, err := hex.DecodeString(credSigHex)
	if err != nil || len(sigBytes) != ed25519.SignatureSize {
		return fmt.Errorf("invalid credential signature format")
	}
	msg := []byte(fmt.Sprintf("CREDENTIAL:%s:%s", electionID, strings.ToLower(bp.CommitmentID)))
	if !ed25519.Verify(ed25519.PublicKey(pubBytes), msg, sigBytes) {
		return fmt.Errorf("unauthorized ballot: Ed25519 credential signature invalid")
	}

	p, _ := new(big.Int).SetString(rfc3526PHex, 16)
	q := new(big.Int).Sub(p, big.NewInt(1))
	q.Div(q, big.NewInt(2))
	g := big.NewInt(2)
	one := big.NewInt(1)

	pkHex := bp.CommitmentID
	nfPointHex := bp.NFPoint
	t1Hex := bp.T1
	t2Hex := bp.T2

	pk, ok1 := new(big.Int).SetString(pkHex, 16)
	nfPoint, ok2 := new(big.Int).SetString(nfPointHex, 16)
	t1, ok3 := new(big.Int).SetString(t1Hex, 16)
	t2, ok4 := new(big.Int).SetString(t2Hex, 16)
	cInt, ok5 := new(big.Int).SetString(bp.Challenge, 16)
	rInt, ok6 := new(big.Int).SetString(bp.Response, 16)
	if !ok1 || !ok2 || !ok3 || !ok4 || !ok5 || !ok6 {
		return fmt.Errorf("invalid hex in DLEQ binding proof")
	}

	// Enforce unique canonical lowercase hex encoding (no leading zeros or uppercase)
	if pkHex != pk.Text(16) || nfPointHex != nfPoint.Text(16) || t1Hex != t1.Text(16) || t2Hex != t2.Text(16) {
		return fmt.Errorf("non-canonical hex encoding in DLEQ binding proof")
	}

	if pk.Cmp(one) <= 0 || pk.Cmp(p) >= 0 || nfPoint.Cmp(one) <= 0 || nfPoint.Cmp(p) >= 0 {
		return fmt.Errorf("DLEQ group element out of range")
	}
	if new(big.Int).Exp(pk, q, p).Cmp(one) != 0 || new(big.Int).Exp(nfPoint, q, p).Cmp(one) != 0 {
		return fmt.Errorf("DLEQ subgroup membership check failed")
	}

	expectedNF := sha256Hex(fmt.Sprintf("AEGIS-NF:%s:%s", electionID, nfPointHex))
	if !strings.EqualFold(bp.Nullifier, expectedNF) {
		return fmt.Errorf("nullifier hash does not match nf_point")
	}

	preimage := fmt.Sprintf("%s|%s|%s|%s|%s|%s", pkHex, nfPointHex, electionID, bp.BallotCommitment, t1Hex, t2Hex)
	cHash, _ := new(big.Int).SetString(sha256Hex(preimage), 16)
	cHash.Mod(cHash, q)
	if cInt.Cmp(cHash) != 0 {
		return fmt.Errorf("DLEQ Fiat-Shamir challenge mismatch")
	}

	// h_E = ((sha256("AEGIS-NULLIFIER-GEN:" + electionID) mod (p-4)) + 2)^2 mod p
	genDigest := sha256Hex("AEGIS-NULLIFIER-GEN:" + electionID)
	genSeed, _ := new(big.Int).SetString(genDigest, 16)
	pMinus4 := new(big.Int).Sub(p, big.NewInt(4))
	genSeed.Mod(genSeed, pMinus4)
	genSeed.Add(genSeed, big.NewInt(2))
	hE := new(big.Int).Exp(genSeed, big.NewInt(2), p)

	lhs1 := new(big.Int).Exp(g, rInt, p)
	rhs1 := new(big.Int).Exp(pk, cInt, p)
	rhs1.Mul(t1, rhs1)
	rhs1.Mod(rhs1, p)
	if lhs1.Cmp(rhs1) != 0 {
		return fmt.Errorf("DLEQ equation 1 failed")
	}

	lhs2 := new(big.Int).Exp(hE, rInt, p)
	rhs2 := new(big.Int).Exp(nfPoint, cInt, p)
	rhs2.Mul(t2, rhs2)
	rhs2.Mod(rhs2, p)
	if lhs2.Cmp(rhs2) != 0 {
		return fmt.Errorf("DLEQ equation 2 failed")
	}

	return nil
}

const (
	defaultFinalizerMSP = "Org1MSP"
	finalizerAttrName   = "role"
	finalizerAttrValue  = "election_finalizer"
)

func isLowerHex64(s string) bool {
	if len(s) != 64 {
		return false
	}
	for i := 0; i < len(s); i++ {
		c := s[i]
		if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')) {
			return false
		}
	}
	return true
}

// InitElection initializes a new election parameters on the ledger
func (s *SmartContract) InitElection(ctx contractapi.TransactionContextInterface, electionID string, title string, candidatesJSON string, pubKeyN string, pubKeyG string, authorityPubKeyHex string) error {
	if !isLowerHex64(strings.ToLower(authorityPubKeyHex)) {
		return fmt.Errorf("authorityPubKeyHex must be a valid 64-char hex Ed25519 public key")
	}
	exists, err := ctx.GetStub().GetState("ELECTION_" + electionID)
	if err != nil {
		return fmt.Errorf("failed to read world state: %v", err)
	}
	if exists != nil {
		return fmt.Errorf("election %s already exists", electionID)
	}

	var candidates []string
	if err := json.Unmarshal([]byte(candidatesJSON), &candidates); err != nil {
		return fmt.Errorf("failed to parse candidates JSON: %v", err)
	}

	creatorMSP, err := ctx.GetClientIdentity().GetMSPID()
	if err != nil || creatorMSP == "" {
		return fmt.Errorf("cannot determine election creator MSP: %v", err)
	}

	meta := ElectionMetadata{
		ElectionID:             electionID,
		Title:                  title,
		Candidates:             candidates,
		PublicKeyN:             pubKeyN,
		PublicKeyG:             pubKeyG,
		AuthorityPubKey:        authorityPubKeyHex,
		AuthorizedFinalizerMSP: creatorMSP,
		BallotCount:            0,
		MerkleRoot:             "0000000000000000000000000000000000000000000000000000000000000000",
		TallyResults:           []int{},
		Status:                 "ACTIVE",
	}

	metaBytes, _ := json.Marshal(meta)
	return ctx.GetStub().PutState("ELECTION_"+electionID, metaBytes)
}

// CastBallot verifies credential signature, DLEQ binding proof, algebraic 1-of-K ZKP, and nullifier uniqueness atomically
func (s *SmartContract) CastBallot(ctx contractapi.TransactionContextInterface, electionID string, nullifier string, encryptedVectorJSON string, zkpProofJSON string, bindingProofJSON string, credentialSigHex string, timestamp string) error {
	if !isLowerHex64(nullifier) {
		return fmt.Errorf("INVALID_NULLIFIER_ERROR: nullifier must be canonical 64-char lowercase hex")
	}
	// 1. Double Voting Check: Nullifier Uniqueness
	nullifierKey := fmt.Sprintf("NULLIFIER_%s_%s", electionID, nullifier)
	existingNullifier, err := ctx.GetStub().GetState(nullifierKey)
	if err != nil {
		return fmt.Errorf("failed to read nullifier state: %v", err)
	}
	if existingNullifier != nil {
		return fmt.Errorf("DOUBLE_VOTING_ERROR: Nullifier %s has already been recorded on the ledger", nullifier)
	}

	// 2. Fetch Election metadata
	electionBytes, err := ctx.GetStub().GetState("ELECTION_" + electionID)
	if err != nil || electionBytes == nil {
		return fmt.Errorf("election %s not found on ledger", electionID)
	}
	var meta ElectionMetadata
	if err := json.Unmarshal(electionBytes, &meta); err != nil {
		return fmt.Errorf("corrupt election metadata: %v", err)
	}
	if meta.Status != "ACTIVE" {
		return fmt.Errorf("voting is closed for election %s (current status: %s)", electionID, meta.Status)
	}

	// 3. On-Chain Ed25519 Credential + Chaum-Pedersen DLEQ Nullifier Verification
	expectedCommitment, err := ballotCommitment(electionID, meta.PublicKeyN, encryptedVectorJSON)
	if err != nil {
		return err
	}
	if err := verifyDLEQAndCredential(bindingProofJSON, credentialSigHex, meta.AuthorityPubKey, electionID, nullifier, expectedCommitment); err != nil {
		return fmt.Errorf("CREDENTIAL_BINDING_ERROR: %v", err)
	}

	// 4. On-Chain Algebraic Paillier CDS94 1-of-K ZKP Verification
	if err := verifyPaillierCDS94(zkpProofJSON, encryptedVectorJSON, meta.PublicKeyN, electionID, nullifier, len(meta.Candidates)); err != nil {
		return fmt.Errorf("ZKP_VERIFICATION_ERROR: %v", err)
	}

	// 5. Mark Nullifier as consumed in the same atomic transaction
	if err := ctx.GetStub().PutState(nullifierKey, []byte("SPENT")); err != nil {
		return fmt.Errorf("failed to store nullifier: %v", err)
	}

	// 6. Record Ballot
	txID := ctx.GetStub().GetTxID()
	ballot := BallotRecord{
		TxID:            txID,
		ElectionID:      electionID,
		Nullifier:       nullifier,
		EncryptedVector: encryptedVectorJSON,
		ZKPProof:        zkpProofJSON,
		BindingProof:    bindingProofJSON,
		Timestamp:       timestamp,
	}

	ballotBytes, _ := json.Marshal(ballot)
	ballotKey := fmt.Sprintf("BALLOT_%s_%s", electionID, nullifier)
	return ctx.GetStub().PutState(ballotKey, ballotBytes)
}

// FinalizeTally commits the Merkle root and homomorphic tally totals on-chain under 2-of-3 endorsement
func (s *SmartContract) FinalizeTally(ctx contractapi.TransactionContextInterface, electionID string, merkleRoot string, tallyResultsJSON string) error {
	electionBytes, err := ctx.GetStub().GetState("ELECTION_" + electionID)
	if err != nil || electionBytes == nil {
		return fmt.Errorf("election %s not found on ledger", electionID)
	}
	var meta ElectionMetadata
	if err := json.Unmarshal(electionBytes, &meta); err != nil {
		return fmt.Errorf("corrupt election metadata: %v", err)
	}
	if err := authorizeFinalizer(ctx, meta.AuthorizedFinalizerMSP); err != nil {
		return err
	}
	if meta.Status != "ACTIVE" {
		return fmt.Errorf("cannot finalize election in state %s", meta.Status)
	}
	if !isLowerHex64(merkleRoot) {
		return fmt.Errorf("invalid Merkle root")
	}
	var results []int
	if err := json.Unmarshal([]byte(tallyResultsJSON), &results); err != nil {
		return fmt.Errorf("invalid tally_results JSON: %v", err)
	}
	ballots, err := s.QueryAllBallots(ctx, electionID)
	if err != nil {
		return fmt.Errorf("cannot count committed ballots: %w", err)
	}
	if err := validateTallyTotals(results, len(meta.Candidates), len(ballots)); err != nil {
		return err
	}
	meta.BallotCount = len(ballots)
	meta.MerkleRoot = merkleRoot
	meta.TallyResults = results
	meta.Status = "TALLIED"

	updatedMetaBytes, _ := json.Marshal(meta)
	return ctx.GetStub().PutState("ELECTION_"+electionID, updatedMetaBytes)
}

func authorizeFinalizer(ctx contractapi.TransactionContextInterface, expectedMSP string) error {
	ci := ctx.GetClientIdentity()
	if ci == nil {
		return fmt.Errorf("UNAUTHORIZED_FINALIZER: missing client identity")
	}
	callerMSP, err := ci.GetMSPID()
	if err != nil || callerMSP == "" {
		return fmt.Errorf("UNAUTHORIZED_FINALIZER: cannot determine caller MSP: %v", err)
	}
	targetMSP := expectedMSP
	if targetMSP == "" {
		targetMSP = defaultFinalizerMSP
	}
	if callerMSP != targetMSP {
		return fmt.Errorf("UNAUTHORIZED_FINALIZER: caller MSP %s is not authorized (expected %s)", callerMSP, targetMSP)
	}
	val, found, err := ci.GetAttributeValue(finalizerAttrName)
	if err != nil {
		return fmt.Errorf("UNAUTHORIZED_FINALIZER: failed to read %s attribute: %v", finalizerAttrName, err)
	}
	if !found || val != finalizerAttrValue {
		return fmt.Errorf("UNAUTHORIZED_FINALIZER: caller lacks required %s=%s attribute", finalizerAttrName, finalizerAttrValue)
	}
	return nil
}

// validateTallyTotals checks the shape and ballot count of a single-choice result.
func validateTallyTotals(results []int, candidateCount int, ballotCount int) error {
	if candidateCount == 0 || len(results) != candidateCount {
		return fmt.Errorf("tally must contain one total per candidate")
	}
	remaining := ballotCount
	for _, total := range results {
		if total < 0 || total > remaining {
			return fmt.Errorf("invalid candidate total for committed ballot count")
		}
		remaining -= total
	}
	if remaining != 0 {
		return fmt.Errorf("candidate totals must sum to committed ballot count")
	}
	return nil
}

// QueryElection returns metadata for a given election
func (s *SmartContract) QueryElection(ctx contractapi.TransactionContextInterface, electionID string) (*ElectionMetadata, error) {
	bytes, err := ctx.GetStub().GetState("ELECTION_" + electionID)
	if err != nil {
		return nil, fmt.Errorf("failed to read from world state: %v", err)
	}
	if bytes == nil {
		return nil, fmt.Errorf("election %s does not exist", electionID)
	}
	var meta ElectionMetadata
	json.Unmarshal(bytes, &meta)
	return &meta, nil
}

// QueryAllBallots returns all recorded ballots for an election for independent consortium audit
func (s *SmartContract) QueryAllBallots(ctx contractapi.TransactionContextInterface, electionID string) ([]*BallotRecord, error) {
	startKey := fmt.Sprintf("BALLOT_%s_", electionID)
	endKey := fmt.Sprintf("BALLOT_%s_~", electionID)
	iter, err := ctx.GetStub().GetStateByRange(startKey, endKey)
	if err != nil {
		return nil, fmt.Errorf("failed to query ballots: %v", err)
	}
	defer iter.Close()

	var ballots []*BallotRecord
	for iter.HasNext() {
		kv, err := iter.Next()
		if err != nil {
			return nil, err
		}
		var b BallotRecord
		if err := json.Unmarshal(kv.Value, &b); err != nil {
			return nil, fmt.Errorf("invalid ballot record %s: %w", kv.Key, err)
		}
		ballots = append(ballots, &b)
	}
	return ballots, nil
}

func main() {
	cc, err := contractapi.NewChaincode(&SmartContract{})
	if err != nil {
		log.Panicf("Error creating AegisVote chaincode: %v", err)
	}
	if err := cc.Start(); err != nil {
		log.Panicf("Error starting AegisVote chaincode: %v", err)
	}
}

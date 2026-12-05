package main

import (
	"crypto/x509"
	"encoding/json"
	"fmt"
	"strings"
	"testing"

	"github.com/hyperledger/fabric-chaincode-go/pkg/cid"
	"github.com/hyperledger/fabric-chaincode-go/shim"
	"github.com/hyperledger/fabric-contract-api-go/contractapi"
	"github.com/hyperledger/fabric-protos-go/ledger/queryresult"
)

type mockClientIdentity struct {
	mspID string
	attrs map[string]string
}

func (m *mockClientIdentity) GetID() (string, error) { return "mock-id", nil }
func (m *mockClientIdentity) GetMSPID() (string, error) {
	return m.mspID, nil
}
func (m *mockClientIdentity) GetAttributeValue(attrName string) (string, bool, error) {
	v, ok := m.attrs[attrName]
	return v, ok, nil
}
func (m *mockClientIdentity) AssertAttributeValue(attrName, attrValue string) error {
	v, ok := m.attrs[attrName]
	if !ok || v != attrValue {
		return fmt.Errorf("attribute %s mismatch", attrName)
	}
	return nil
}
func (m *mockClientIdentity) GetX509Certificate() (*x509.Certificate, error) { return nil, nil }

type mockStateIterator struct {
	items []*queryresult.KV
	idx   int
}

func (it *mockStateIterator) HasNext() bool { return it.idx < len(it.items) }
func (it *mockStateIterator) Next() (*queryresult.KV, error) {
	item := it.items[it.idx]
	it.idx++
	return item, nil
}
func (it *mockStateIterator) Close() error { return nil }

type mockStub struct {
	shim.ChaincodeStubInterface
	state map[string][]byte
}

func (s *mockStub) GetState(key string) ([]byte, error) {
	return s.state[key], nil
}

func (s *mockStub) PutState(key string, value []byte) error {
	s.state[key] = append([]byte(nil), value...)
	return nil
}

func (s *mockStub) GetStateByRange(startKey, endKey string) (shim.StateQueryIteratorInterface, error) {
	var items []*queryresult.KV
	for k, v := range s.state {
		if k >= startKey && k < endKey {
			items = append(items, &queryresult.KV{Key: k, Value: v})
		}
	}
	return &mockStateIterator{items: items}, nil
}

type mockTxContext struct {
	contractapi.TransactionContextInterface
	stub *mockStub
	ci   cid.ClientIdentity
}

func (c *mockTxContext) GetStub() shim.ChaincodeStubInterface  { return c.stub }
func (c *mockTxContext) GetClientIdentity() cid.ClientIdentity { return c.ci }

func setupElectionForAuthTest(t *testing.T) (*SmartContract, *mockStub) {
	t.Helper()
	sc := &SmartContract{}
	stub := &mockStub{state: make(map[string][]byte)}
	initCtx := &mockTxContext{
		stub: stub,
		ci:   &mockClientIdentity{mspID: "Org1MSP"},
	}
	err := sc.InitElection(
		initCtx,
		"el-auth-1",
		"Auth Test Election",
		`["CandA","CandB"]`,
		"12345",
		"12346",
		strings.Repeat("a", 64),
	)
	if err != nil {
		t.Fatalf("InitElection failed: %v", err)
	}
	ballotBytes, _ := json.Marshal(BallotRecord{
		TxID:       "tx1",
		ElectionID: "el-auth-1",
		Nullifier:  strings.Repeat("1", 64),
	})
	stub.state["BALLOT_el-auth-1_"+strings.Repeat("1", 64)] = ballotBytes
	return sc, stub
}

func TestFinalizeTallyAuthorization(t *testing.T) {
	merkle := strings.Repeat("b", 64)
	cases := []struct {
		name       string
		mspID      string
		attrs      map[string]string
		wantAllow  bool
		wantStatus string
	}{
		{
			name:       "authorized finalizer in Org1MSP",
			mspID:      "Org1MSP",
			attrs:      map[string]string{"role": "election_finalizer"},
			wantAllow:  true,
			wantStatus: "TALLIED",
		},
		{
			name:       "regular user in Org1MSP without finalizer role",
			mspID:      "Org1MSP",
			attrs:      map[string]string{},
			wantAllow:  false,
			wantStatus: "ACTIVE",
		},
		{
			name:       "observer in Org2MSP without role",
			mspID:      "Org2MSP",
			attrs:      map[string]string{},
			wantAllow:  false,
			wantStatus: "ACTIVE",
		},
		{
			name:       "finalizer role in wrong MSP (Org2MSP)",
			mspID:      "Org2MSP",
			attrs:      map[string]string{"role": "election_finalizer"},
			wantAllow:  false,
			wantStatus: "ACTIVE",
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			sc, stub := setupElectionForAuthTest(t)
			ctx := &mockTxContext{
				stub: stub,
				ci:   &mockClientIdentity{mspID: tc.mspID, attrs: tc.attrs},
			}
			err := sc.FinalizeTally(ctx, "el-auth-1", merkle, `[1,0]`)
			if (err == nil) != tc.wantAllow {
				t.Fatalf("FinalizeTally err = %v, wantAllow = %v", err, tc.wantAllow)
			}
			if !tc.wantAllow && !strings.Contains(err.Error(), "UNAUTHORIZED_FINALIZER") {
				t.Fatalf("expected UNAUTHORIZED_FINALIZER error, got: %v", err)
			}
			meta, qErr := sc.QueryElection(ctx, "el-auth-1")
			if qErr != nil {
				t.Fatalf("QueryElection failed: %v", qErr)
			}
			if meta.Status != tc.wantStatus {
				t.Fatalf("status = %s, want %s", meta.Status, tc.wantStatus)
			}
			if !tc.wantAllow && len(meta.TallyResults) != 0 {
				t.Fatalf("expected empty tally_results on denial, got %v", meta.TallyResults)
			}
		})
	}
}

func TestValidateTallyTotals(t *testing.T) {
	cases := []struct {
		name   string
		totals []int
		valid  bool
	}{
		{"valid result", []int{2, 1}, true},
		{"wrong number of candidates", []int{3}, false},
		{"negative total", []int{-1, 4}, false},
		{"too many votes", []int{2, 2}, false},
		{"missing votes", []int{1, 1}, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if err := validateTallyTotals(tc.totals, 2, 3); (err == nil) != tc.valid {
				t.Fatalf("validateTallyTotals returned %v", err)
			}
		})
	}
}

func TestBallotCommitmentTranscript(t *testing.T) {
	const vector = `[{"ciphertext":"123","exponent":0},{"ciphertext":"456","exponent":0}]`
	const expected = "5b26918a7601c3c2499bf149f11f2b9662de7bccb4c097d778dcd1b556a2083a"
	got, err := ballotCommitment("é|1", "77", vector)
	if err != nil || got != expected {
		t.Fatalf("ballot commitment = %q, %v", got, err)
	}
	for _, invalid := range []string{
		`[{"ciphertext":"0123","exponent":0}]`,
		`[{"ciphertext":"123","exponent":1}]`,
		`[{"ciphertext":"123"}]`,
	} {
		if _, err := ballotCommitment("é|1", "77", invalid); err == nil {
			t.Errorf("accepted invalid integer ballot %s", invalid)
		}
	}
}

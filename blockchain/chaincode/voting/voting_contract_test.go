package main

import "testing"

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

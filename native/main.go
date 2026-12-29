// Batch adapter for the two upstream codecs. One JSON request and reply per line.
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"github.com/metacubex/mihomo/component/trie"
	P "github.com/metacubex/mihomo/constant/provider"
	"github.com/metacubex/mihomo/rules/provider"
	"github.com/sagernet/sing-box/common/srs"
	"github.com/sagernet/sing-box/option"
	"os"
)

type request struct {
	Mode             string
	Path             string
	Domains, Queries []string
}

func run(q request) (any, error) {
	if q.Mode == "match" {
		var b trie.DomainSetBuilder
		for _, s := range q.Domains {
			if err := b.Insert(s); err != nil {
				return nil, err
			}
		}
		set := b.Build()
		out := map[string]bool{}
		for _, s := range q.Queries {
			out[s] = set.Has(s)
		}
		return out, nil
	}
	data, err := os.ReadFile(q.Path)
	if err != nil {
		return nil, err
	}
	var buf bytes.Buffer
	switch q.Mode {
	case "compile":
		var rules option.PlainRuleSetCompat
		if err = json.Unmarshal(data, &rules); err != nil {
			return nil, err
		}
		if err = srs.Write(&buf, rules.Options, rules.Version); err != nil {
			return nil, err
		}
		if err = os.WriteFile(q.Path[:len(q.Path)-5]+".srs", buf.Bytes(), 0644); err != nil {
			return nil, err
		}
		data = buf.Bytes()
		fallthrough
	case "read":
		return srs.Read(bytes.NewReader(data), true)
	default:
		behavior, err := P.ParseBehavior(q.Mode)
		if err != nil {
			return nil, err
		}
		if err = provider.ConvertToMrs(data, behavior, P.MrsRule, &buf); err != nil {
			return nil, err
		}
		return buf.String(), nil
	}
}
func main() {
	dec, enc := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var q request
		if err := dec.Decode(&q); err != nil {
			return
		}
		v, err := run(q)
		if err != nil {
			fmt.Fprintln(os.Stderr, q.Path, err)
			os.Exit(1)
		}
		if err = enc.Encode(v); err != nil {
			panic(err)
		}
	}
}

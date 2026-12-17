// Package grafana reads the Grafana dashboards of a test run and drives a
// local Grafana: it finds dashboards and panels by title and renders panels.
package grafana

import (
	"archive/tar"
	"compress/gzip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
)

const (
	stackPrefix = "monitoring_data_stack_"
	stackSuffix = ".tar.gz"
)

// maxDashboardSize bounds a dashboard file read from an archive. Generated
// dashboards stay under a few MB.
var maxDashboardSize int64 = 64 << 20

// Panel is a panel of a dashboard. Queries holds the expressions of the
// queries it draws.
type Panel struct {
	ID      int
	Title   string
	Type    string
	Unit    string
	Queries []string
}

// Dashboard is a dashboard that a local Grafana serves, with its panels in
// layout order.
type Dashboard struct {
	UID    string
	Slug   string
	Title  string
	Panels []Panel
}

// v2Dashboard is a dashboard in the dashboard.grafana.app/v2 shape, the one
// Grafana serves every dashboard in, whatever shape its file has.
type v2Dashboard struct {
	Spec struct {
		Title    string               `json:"title"`
		Elements map[string]v2Element `json:"elements"`
		Layout   v2Node               `json:"layout"`
	} `json:"spec"`
}

type v2Element struct {
	Kind string `json:"kind"`
	Spec struct {
		ID    int    `json:"id"`
		Title string `json:"title"`
		Data  struct {
			Spec struct {
				Queries []struct {
					Spec struct {
						Hidden bool `json:"hidden"`
						Query  struct {
							Spec struct {
								Expr string `json:"expr"`
							} `json:"spec"`
						} `json:"query"`
					} `json:"spec"`
				} `json:"queries"`
			} `json:"spec"`
		} `json:"data"`
		VizConfig struct {
			Group string `json:"group"`
			Spec  struct {
				FieldConfig struct {
					Defaults struct {
						Unit string `json:"unit"`
					} `json:"defaults"`
				} `json:"fieldConfig"`
			} `json:"spec"`
		} `json:"vizConfig"`
	} `json:"spec"`
}

// panel returns the element as a panel.
func (e v2Element) panel() Panel {
	typ := e.Spec.VizConfig.Group
	if typ == "" {
		typ = e.Kind
	}
	var queries []string
	for _, q := range e.Spec.Data.Spec.Queries {
		if expr := q.Spec.Query.Spec.Expr; expr != "" && !q.Spec.Hidden {
			queries = append(queries, expr)
		}
	}
	return Panel{
		ID:      e.Spec.ID,
		Title:   e.Spec.Title,
		Type:    typ,
		Unit:    e.Spec.VizConfig.Spec.FieldConfig.Defaults.Unit,
		Queries: queries,
	}
}

// v2Node is a layout, a row, a tab or a layout item.
type v2Node struct {
	Spec struct {
		Rows    []v2Node `json:"rows"`
		Tabs    []v2Node `json:"tabs"`
		Items   []v2Node `json:"items"`
		Layout  *v2Node  `json:"layout"`
		Element *struct {
			Name string `json:"name"`
		} `json:"element"`
	} `json:"spec"`
}

// panels returns the panels that the layout places, in layout order: rows
// and tabs in turn, collapsed ones included.
func (d v2Dashboard) panels() []Panel {
	var panels []Panel
	seen := map[string]bool{}
	var walk func(n v2Node)
	walk = func(n v2Node) {
		if ref := n.Spec.Element; ref != nil && !seen[ref.Name] {
			seen[ref.Name] = true
			if e, ok := d.Spec.Elements[ref.Name]; ok {
				panels = append(panels, e.panel())
			}
		}
		if n.Spec.Layout != nil {
			walk(*n.Spec.Layout)
		}
		for _, list := range [][]v2Node{n.Spec.Rows, n.Spec.Tabs, n.Spec.Items} {
			for _, child := range list {
				walk(child)
			}
		}
	}
	walk(d.Spec.Layout)
	return panels
}

// IsStackArchive reports whether name is the monitoring stack archive of an
// SCT monitor-set.
func IsStackArchive(name string) bool {
	return strings.HasPrefix(name, stackPrefix) && strings.HasSuffix(name, stackSuffix)
}

// StackVersion returns the dashboard version in the name of a monitoring
// stack archive, monitoring_data_stack_<branch>_<version>.tar.gz.
func StackVersion(name string) (string, error) {
	if !IsStackArchive(name) || strings.ContainsAny(name, `/\`) {
		return "", fmt.Errorf("%q is not a monitoring stack archive", name)
	}
	rest := strings.TrimSuffix(strings.TrimPrefix(name, stackPrefix), stackSuffix)
	i := strings.LastIndexByte(rest, '_')
	if i <= 0 || i == len(rest)-1 {
		return "", fmt.Errorf("%q names no branch and version", name)
	}
	return rest[i+1:], nil
}

// Extracted counts the dashboards that ExtractDashboards wrote.
type Extracted struct {
	Versioned int // from grafana/build/ver_<version>
	Addons    int // from sct_monitoring_addons
}

// ExtractDashboards reads the gzip tar stream of a monitoring stack archive
// and writes the dashboards of version, and the SCT add-on dashboards, flat
// into dest.
func ExtractDashboards(r io.Reader, version, dest string) (Extracted, error) {
	var n Extracted
	gz, err := gzip.NewReader(r)
	if err != nil {
		return n, fmt.Errorf("reading monitoring stack: %w", err)
	}
	defer func() { _ = gz.Close() }()

	verDir := "/grafana/build/ver_" + version
	tr := tar.NewReader(gz)
	for {
		hdr, err := tr.Next()
		if errors.Is(err, io.EOF) {
			return n, nil
		}
		if err != nil {
			return n, fmt.Errorf("reading monitoring stack: %w", err)
		}
		name := path.Clean("/" + hdr.Name)
		dir := path.Dir(name)
		versioned := strings.HasSuffix(dir, verDir)
		if hdr.Typeflag != tar.TypeReg || path.Ext(name) != ".json" ||
			(!versioned && !strings.HasSuffix(dir, "/sct_monitoring_addons")) {
			continue
		}
		if hdr.Size > maxDashboardSize {
			continue
		}
		raw, err := io.ReadAll(io.LimitReader(tr, maxDashboardSize))
		if err != nil {
			return n, fmt.Errorf("reading %s: %w", hdr.Name, err)
		}
		dash, ok := dashboardJSON(raw)
		if !ok {
			continue
		}
		if err := writeDashboard(dest, path.Base(name), dash); err != nil {
			return n, err
		}
		if versioned {
			n.Versioned++
		} else {
			n.Addons++
		}
	}
}

// dashboardJSON returns the dashboard object in raw, unwrapping
// {"dashboard": {...}}, and false when raw holds no dashboard. A dashboard
// has panels or rows, or is a dashboard.grafana.app resource with elements.
func dashboardJSON(raw []byte) ([]byte, bool) {
	var obj map[string]json.RawMessage
	if json.Unmarshal(raw, &obj) != nil {
		return nil, false
	}
	if inner, ok := obj["dashboard"]; ok {
		raw = inner
		obj = nil
		if json.Unmarshal(raw, &obj) != nil {
			return nil, false
		}
	}
	_, panels := obj["panels"]
	_, rows := obj["rows"]
	return raw, panels || rows || isResource(obj)
}

// isResource reports whether obj is a dashboard.grafana.app/v2 dashboard,
// the shape scylla-monitoring generates for Grafana 13.
func isResource(obj map[string]json.RawMessage) bool {
	var apiVersion string
	if json.Unmarshal(obj["apiVersion"], &apiVersion) != nil ||
		!strings.HasPrefix(apiVersion, "dashboard.grafana.app/") {
		return false
	}
	var spec map[string]json.RawMessage
	if json.Unmarshal(obj["spec"], &spec) != nil {
		return false
	}
	_, elements := spec["elements"]
	return elements
}

// writeDashboard writes data as dir/base, or as base with a -2, -3 suffix
// when a dashboard of that name is already there.
func writeDashboard(dir, base string, data []byte) error {
	if !filepath.IsLocal(base) || filepath.Base(base) != base {
		return fmt.Errorf("%q is not a single path element", base)
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return fmt.Errorf("creating dashboards directory: %w", err)
	}
	stem := strings.TrimSuffix(base, ".json")
	name := base
	for i := 2; ; i++ {
		f, err := os.OpenFile(filepath.Join(dir, name), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
		if errors.Is(err, os.ErrExist) {
			name = fmt.Sprintf("%s-%d.json", stem, i)
			continue
		}
		if err != nil {
			return fmt.Errorf("writing dashboard %s: %w", name, err)
		}
		if _, err := f.Write(data); err != nil {
			_ = f.Close()
			return fmt.Errorf("writing dashboard %s: %w", name, err)
		}
		return f.Close()
	}
}

// datasourceUID is the shape of a datasource uid that is safe to write into
// provisioning: Grafana's own uid alphabet, no ${variable}.
var datasourceUID = regexp.MustCompile(`^[A-Za-z0-9_-]{1,40}$`)

// DashboardDatasourceUIDs returns, sorted, the uids of the Prometheus
// datasources that the dashboard files in dir name: {"type": "prometheus",
// "uid": X} in the classic shape, and {"group": "prometheus", "datasource":
// {"name": X}} in the v2 one. Variables and uids that are not a plain uid
// are left out.
func DashboardDatasourceUIDs(dir string) ([]string, error) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	found := map[string]bool{}
	for _, e := range entries {
		if e.IsDir() || filepath.Ext(e.Name()) != ".json" {
			continue
		}
		raw, err := os.ReadFile(filepath.Join(dir, e.Name()))
		if err != nil {
			return nil, err
		}
		var doc any
		if json.Unmarshal(raw, &doc) != nil {
			continue
		}
		collectDatasourceUIDs(doc, found)
	}
	uids := make([]string, 0, len(found))
	for uid := range found {
		uids = append(uids, uid)
	}
	slices.Sort(uids)
	return uids, nil
}

func collectDatasourceUIDs(v any, found map[string]bool) {
	switch v := v.(type) {
	case map[string]any:
		if v["type"] == "prometheus" {
			if uid, ok := v["uid"].(string); ok && datasourceUID.MatchString(uid) {
				found[uid] = true
			}
		}
		if v["group"] == "prometheus" {
			if ds, ok := v["datasource"].(map[string]any); ok {
				if uid, ok := ds["name"].(string); ok && datasourceUID.MatchString(uid) {
					found[uid] = true
				}
			}
		}
		for _, child := range v {
			collectDatasourceUIDs(child, found)
		}
	case []any:
		for _, child := range v {
			collectDatasourceUIDs(child, found)
		}
	}
}

// PanelByID returns the panel whose id is id.
func PanelByID(panels []Panel, id int) (Panel, error) {
	for _, p := range panels {
		if p.ID == id {
			return p, nil
		}
	}
	return Panel{}, fmt.Errorf("no panel has the id %d; argus grafana panels lists the ids", id)
}

// FindPanel returns the first panel whose title is title in any case, or else
// the first whose title holds it, and every other panel that matches.
func FindPanel(panels []Panel, title string) (Panel, []Panel, error) {
	want := strings.ToLower(title)
	var matches []Panel
	var titles []string
	pick := -1
	for _, p := range panels {
		if p.Title == "" {
			continue
		}
		titles = append(titles, p.Title)
		if !strings.Contains(strings.ToLower(p.Title), want) {
			continue
		}
		if pick < 0 || (strings.EqualFold(p.Title, title) && !strings.EqualFold(matches[pick].Title, title)) {
			pick = len(matches)
		}
		matches = append(matches, p)
	}
	if pick < 0 {
		return Panel{}, nil, fmt.Errorf("no panel title contains %q; the panels are:\n  %s",
			title, strings.Join(titles, "\n  "))
	}
	return matches[pick], slices.Delete(slices.Clone(matches), pick, pick+1), nil
}

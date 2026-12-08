#!/usr/bin/env bash
set -euo pipefail

base_sha=$1
output_dir=$2
mkdir -p "$output_dir"
base_dir=$(mktemp -d)
trap 'rm -rf "$base_dir"' EXIT

build_dependencies() {
  local chart=$1
  if [[ $(yq '.dependencies | length' "$chart/Chart.yaml") -gt 0 && ! -f "$chart/Chart.lock" ]]; then
    echo "::error::$chart declares dependencies and must include a Chart.lock" >&2
    return 1
  fi
  helm dependency build "$chart"
}

migration_values=(--set migrations.enabled=true --set-string migrations.runId=ci-check)

render() {
  local chart=$1 destination=$2
  shift 2
  helm template realworld "$chart" --namespace realworld --kube-version "$KUBERNETES_VERSION" \
    --include-crds "$@" > "$destination"
}

build_dependencies helm
helm lint --strict helm
helm lint --strict helm "${migration_values[@]}"
helm lint --strict helm -f helm/values-dev.yaml
render helm "$output_dir/candidate.yaml"
render helm "$output_dir/candidate-migrations.yaml" "${migration_values[@]}"
render helm "$output_dir/candidate-dev.yaml" -f helm/values-dev.yaml

if git cat-file -e "$base_sha:helm/Chart.yaml" 2>/dev/null; then
  git archive "$base_sha" helm | tar -xf - -C "$base_dir"
  build_dependencies "$base_dir/helm"
  render "$base_dir/helm" "$output_dir/base.yaml"
  render "$base_dir/helm" "$output_dir/base-migrations.yaml" "${migration_values[@]}"
else
  touch "$output_dir/base.yaml" "$output_dir/base-migrations.yaml"
fi

if [[ -f "$base_dir/helm/values-dev.yaml" ]]; then
  render "$base_dir/helm" "$output_dir/base-dev.yaml" -f "$base_dir/helm/values-dev.yaml"
else
  touch "$output_dir/base-dev.yaml"
fi

for suffix in '' '-migrations' '-dev'; do
  diff_rc=0
  diff -u --label "base${suffix}.yaml" --label "candidate${suffix}.yaml" \
    "$output_dir/base${suffix}.yaml" "$output_dir/candidate${suffix}.yaml" \
    > "$output_dir/manifests${suffix}.diff" || diff_rc=$?
  if [[ $diff_rc -gt 1 ]]; then
    exit "$diff_rc"
  fi
done

{
  printf '## Rendered Helm manifest changes\n\n'
  for diff_file in "$output_dir/manifests.diff" "$output_dir/manifests-migrations.diff" "$output_dir/manifests-dev.diff"; do
    printf '### %s\n\n' "$(basename "$diff_file")"
    if [[ -s $diff_file ]]; then
      sed -n '1,250s/^/    /p' "$diff_file"
      printf '\nFull diff is available in the Helm manifests artifact.\n\n'
    else
      printf 'No changes.\n\n'
    fi
  done
} >> "$GITHUB_STEP_SUMMARY"

kubeconform -strict -summary -kubernetes-version "$KUBERNETES_VERSION" \
  -schema-location default \
  -schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/b7e2015f4fc9d36f1bce381da7ab937f0a6e68f0/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json' \
  "$output_dir/candidate.yaml" "$output_dir/candidate-migrations.yaml" "$output_dir/candidate-dev.yaml"

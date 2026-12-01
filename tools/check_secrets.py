"""Reject Git commits/pushes containing credentials; never print secret values."""
from __future__ import annotations

import subprocess
import sys

PATTERN = r"(^|[^A-Za-z0-9])sk-(proj-|svcacct-)?[A-Za-z0-9_-]{20,}"


def check(revision: str) -> bool:
    command = ["git", "grep", "-I", "-l"]
    if revision == "--cached":
        command.append("--cached")
    command += ["-E", PATTERN]
    if revision != "--cached":
        command.append(revision)
    result = subprocess.run(command + ["--"], capture_output=True, text=True)
    if result.returncode not in (0, 1):
        print("Cannot complete credential scan; Git operation blocked.", file=sys.stderr)
        return False
    paths = result.stdout.splitlines()
    tracked = subprocess.check_output(["git", "ls-files"] if revision == "--cached" else ["git", "ls-tree", "-r", "--name-only", revision], text=True).splitlines()
    paths += [name for name in tracked if name == 'settings.json' or name.endswith('.dpapi') or name.rsplit('/', 1)[-1] == '.env']
    if paths:
        print("Credentials/private settings detected; Git operation blocked:", file=sys.stderr)
        for name in paths:
            print(name, file=sys.stderr)
        return False
    return True


def main() -> int:
    if '--push' not in sys.argv:
        return 0 if check('--cached') else 1
    for line in sys.stdin:
        fields = line.split()
        if len(fields) != 4:
            return 1
        local_ref, local_sha, remote_ref, remote_sha = fields
        if set(local_sha) == {'0'}:
            continue
        args = ['git', 'rev-list', local_sha]
        if set(remote_sha) != {'0'}:
            exists = subprocess.run(['git', 'cat-file', '-e', remote_sha], capture_output=True).returncode == 0
            if exists:
                args.append('^' + remote_sha)
        revisions = subprocess.check_output(args, text=True).splitlines()
        # Previously tracked, credential-free settings are allowed in old commits;
        # actual credential patterns are checked for every outgoing tree.
        for revision in revisions:
            result = subprocess.run(['git', 'grep', '-I', '-l', '-E', PATTERN, revision, '--'], capture_output=True, text=True)
            if result.returncode not in (0, 1) or result.stdout:
                print('Push blocked: credential detected in outgoing history (' + revision[:12] + ').', file=sys.stderr)
                return 1
        if not check(local_sha):
            return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

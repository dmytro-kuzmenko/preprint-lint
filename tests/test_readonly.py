from conftest import file_hashes

from preprint_lint.bib.verifier import run_bib_audit


def test_readonly(sample_paper_dir, mock_clients, tmp_path):
    def snapshot():
        hashes = file_hashes(sample_paper_dir)
        return {
            name: (digest, (sample_paper_dir / name).stat().st_mtime_ns)
            for name, digest in hashes.items()
        }

    before = snapshot()
    for offline in (True, False):
        run_bib_audit(
            sample_paper_dir,
            sample_paper_dir / "main.tex",
            offline,
            tmp_path,
            mock_clients,
        )
        assert snapshot() == before

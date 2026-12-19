from realitycheck.cli import main


def _write(tmp_path, bars, trades):
    b, t = tmp_path / "bars.csv", tmp_path / "trades.csv"
    bars.reset_index(names="timestamp").to_csv(b, index=False)
    trades.to_csv(t, index=False)
    return str(t), str(b)


def test_cli_fail_exit_code_and_report_file(alternating_lookahead, tmp_path):
    bars, trades = alternating_lookahead
    t, b = _write(tmp_path, bars, trades)
    out = tmp_path / "report.md"
    code = main([t, "--bars", b, "--random-runs", "20", "--delays", "0,1", "--out", str(out)])
    assert code == 1
    assert "Verdict: FAIL" in out.read_text(encoding="utf-8")


def test_cli_prints_when_no_out(alternating_lookahead, tmp_path, capsys):
    bars, trades = alternating_lookahead
    t, b = _write(tmp_path, bars, trades)
    main([t, "--bars", b, "--random-runs", "20"])
    assert "Backtest reality check" in capsys.readouterr().out


def test_cli_bad_input_is_exit_2_not_traceback(tmp_path, capsys):
    bad = tmp_path / "t.csv"
    bad.write_text("timestamp,price\n2024-01-01,1\n", encoding="utf-8")
    assert main([str(bad)]) == 2
    assert "error:" in capsys.readouterr().err


def test_cli_missing_file_is_exit_2(tmp_path, capsys):
    assert main([str(tmp_path / "nope.csv")]) == 2
    assert "error:" in capsys.readouterr().err

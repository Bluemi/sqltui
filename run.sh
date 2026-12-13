#!/bin/bash

case "$1" in
	t)
		shift
		uv run pytest "$@"
		;;
	rm|run_menu)
		shift
		uv run sqltui-menu "$@"
		;;
	*)
		uv run sqltui "$@"
		;;
esac

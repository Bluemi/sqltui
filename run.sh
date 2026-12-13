#!/bin/bash

case "$1" in
	t)
		shift
		uv run pytest "$@"
		;;
	*)
		uv run sqltui "$@"
		;;
esac

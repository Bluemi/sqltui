#!/bin/bash

case "$1" in
	t)
		shift
		.venv/bin/python pytest
		;;
	*)
		.venv/bin/python tests/main.py "$@"
		;;
esac

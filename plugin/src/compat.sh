#!/bin/sh
# Prints the compatibility module for the Rocq that will load the plugin.
# $1: the rocq binary, $2 and $3: the two candidate sources.
case "$("$1" --print-version | cut -d' ' -f1)" in
  9.0*|9.1*) cat "$2" ;;
  *) cat "$3" ;;
esac

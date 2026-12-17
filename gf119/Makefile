# SPDX-License-Identifier: MIT
ifndef KDIR
KREL ?= $(shell uname -r)
KDIR = /lib/modules/$(KREL)/build
endif
OUT := $(abspath ../target/gf119)
NOUVEAU_SRC ?= $(OUT)/upstream
MODULE := $(OUT)/module

.PHONY: all test
all:
	python3 prepare.py "$(NOUVEAU_SRC)" "$(MODULE)" "$(KDIR)" "$(KREL)"
	$(MAKE) -C "$(KDIR)" M="$(MODULE)" modules
	python3 check_module.py "$(MODULE)/nv410m.ko" "$(KDIR)"
	$(OBJCOPY) --strip-debug "$(MODULE)/nv410m.ko" "$(OUT)/nv410m.ko"

OBJCOPY ?= objcopy
test:
	mkdir -p "$(OUT)"
	$(CC) -std=c11 -O2 -Wall -Wextra -Werror -I/usr/include/drm test_scratch.c -o "$(OUT)/test_scratch"
	"$(OUT)/test_scratch"
	python3 -m unittest -v test_games test_preflight

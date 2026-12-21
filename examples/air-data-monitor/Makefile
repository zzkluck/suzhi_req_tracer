# SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
#
# ADM 大气数据监控器（合成演示）— host build and self-test.
# The C library is pure ISO C11 and needs no third-party dependencies. Only the
# optional `check` target uses the system `python3` for the snapshot/trace check.

CC ?= cc
PYTHON ?= python3
CFLAGS ?= -std=c11 -Wall -Wextra -Werror -pedantic
CPPFLAGS ?= -Iinclude
BUILD_DIR ?= build

SOURCES := $(wildcard src/*.c)
HEADERS := $(wildcard include/*.h)
TEST_BIN := $(BUILD_DIR)/test_adm

.PHONY: all test check clean

all: $(TEST_BIN)

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(TEST_BIN): $(SOURCES) $(HEADERS) tests/test_adm.c | $(BUILD_DIR)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(SOURCES) tests/test_adm.c -o $@

test: $(TEST_BIN)
	./$(TEST_BIN)

check: test
	$(PYTHON) tests/verify_snapshot.py

clean:
	rm -rf $(BUILD_DIR)

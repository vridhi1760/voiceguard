IMAGE ?= voiceguard:latest
PY    ?= python
export PYTHONPATH := src

.PHONY: run docker-build data test local-run clean

## One command for reviewers: build the image and run everything end-to-end.
run: docker-build
	docker run --rm $(IMAGE)

docker-build:
	docker build -t $(IMAGE) .

## Steps executed inside the container (also usable locally)
data:
	$(PY) -m voiceguard generate --out data/generated

test:
	$(PY) -m pytest -q -W ignore

local-run: test
	$(PY) -W ignore -m voiceguard run
	$(PY) -W ignore -m voiceguard eval-gold

clean:
	rm -rf data/generated out .pytest_cache

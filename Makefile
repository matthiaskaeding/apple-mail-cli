.PHONY: test install

test:
	python3 mailread/test_mailread.py -v
	python3 maildraft/test_maildraft.py -v

install:
	./install.sh

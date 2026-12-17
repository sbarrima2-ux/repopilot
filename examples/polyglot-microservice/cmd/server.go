package main

import (
	"fmt"
)

func HandleHealth(status string) string {
	if status == "" {
		return "unknown"
	}
	return fmt.Sprintf("health:%s", status)
}

func main() {
	fmt.Println(HandleHealth("ok"))
}
